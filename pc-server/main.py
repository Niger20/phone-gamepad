"""Servidor asíncrono multi-control UDP + HTTP/WebSocket + Discovery para `phone-gamepad`."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import mimetypes
import re
import socket
import sys
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any

from websockets.asyncio.server import ServerConnection, serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response

SERVER_DIR = Path(__file__).resolve().parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from discovery import (  # noqa: E402
    DISCOVERY_PORT,
    DiscoveryUDPProtocol,
    detect_local_ips,
    get_primary_local_ip,
    print_connection_banner,
    render_qr_svg,
)
from gamepad_driver import (  # noqa: E402
    ViGEmBusUnavailableError,
    VirtualGamepadDriver,
)
from session_manager import (  # noqa: E402
    MAX_SLOTS,
    ControllerSlot,
    GamepadUDPProtocol,
    PacketInputDispatcher,
    SessionManager,
    SlotLimitError,
    SlotNotFoundError,
    SlotProfileError,
    parse_profile_str,
)

logger = logging.getLogger("phone_gamepad.server")

DEFAULT_WEB_DIR = SERVER_DIR.parent / "web-mvp"
APK_CANDIDATES = (
    SERVER_DIR.parent / "mobile-app" / "build" / "app" / "outputs" / "flutter-apk" / "app-release.apk",
    SERVER_DIR.parent / "mobile-app" / "build" / "app" / "outputs" / "apk" / "release" / "app-release.apk",
    SERVER_DIR.parent / "mobile-app" / "build" / "app" / "outputs" / "flutter-apk" / "app-debug.apk",
)

_SLOT_ID_ROUTE = re.compile(r"^/api/slots/(\d+)$")

_CONTENT_TYPE_OVERRIDES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".apk": "application/vnd.android.package-archive",
}

__all__ = [
    "DEFAULT_WEB_DIR",
    "GamepadUDPProtocol",
    "PacketInputDispatcher",
    "SessionManager",
    "detect_local_ips",
    "make_http_request_handler",
    "run_server",
    "run_udp_server",
]


def _find_apk_path() -> Path | None:
    for candidate in APK_CANDIDATES:
        if candidate.is_file():
            return candidate
    return None


def _guess_content_type(file_path: Path) -> str:
    override = _CONTENT_TYPE_OVERRIDES.get(file_path.suffix.lower())
    if override is not None:
        return override
    guessed, _ = mimetypes.guess_type(file_path.name)
    return guessed or "application/octet-stream"


def _make_text_response(status_code: int, reason: str, text: str) -> Response:
    body = text.encode("utf-8")
    headers = Headers(
        [
            ("Content-Type", "text/plain; charset=utf-8"),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"),
        ]
    )
    return Response(status_code, reason, headers, body)


def _make_json_response(status_code: int, reason: str, payload: dict[str, Any]) -> Response:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = Headers(
        [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"),
        ]
    )
    return Response(status_code, reason, headers, body)


def _make_svg_response(svg_bytes: bytes) -> Response:
    headers = Headers(
        [
            ("Content-Type", "image/svg+xml; charset=utf-8"),
            ("Content-Length", str(len(svg_bytes))),
            ("Cache-Control", "no-store"),
        ]
    )
    return Response(200, "OK", headers, svg_bytes)


def _extract_slot_param_from_path(raw_target: str) -> str | None:
    parsed = urllib.parse.urlsplit(raw_target)
    params = urllib.parse.parse_qs(parsed.query)
    return params.get("slot", [None])[0]


def make_http_request_handler(
    web_dir: Path,
    session_manager: SessionManager | None = None,
    web_port_getter: Any | None = None,
    discovery_port_getter: Any | None = None,
):
    """Genera el hook `process_request` de `websockets` para archivos estáticos y API Host."""
    web_root = web_dir.resolve()

    def _build_info(override_ip: str | None = None) -> dict[str, Any]:
        local_ips = detect_local_ips()
        primary_ip = override_ip if override_ip in local_ips else get_primary_local_ip(local_ips)
        wport = web_port_getter() if web_port_getter is not None else None
        dport = discovery_port_getter() if discovery_port_getter is not None else None
        apk_path = _find_apk_path()
        slots = session_manager.list_slots(host_ip=primary_ip, web_port=wport) if session_manager else []
        connected_count = sum(1 for s in slots if s.get("connected"))
        apk_download_url = (
            f"http://{primary_ip}:{wport}/download/app.apk"
            if apk_path is not None and primary_ip and wport is not None
            else None
        )
        return {
            "hostname": socket.gethostname(),
            "local_ips": local_ips,
            "primary_ip": primary_ip,
            "web_port": wport,
            "discovery_port": dport,
            "max_slots": session_manager.max_slots if session_manager else 1,
            "connected_count": connected_count,
            "simulate": session_manager.simulate if session_manager else False,
            "apk_available": apk_path is not None,
            "apk_name": apk_path.name if apk_path is not None else None,
            "apk_download_url": apk_download_url,
            "slots": slots,
        }

    async def process_request(connection: ServerConnection, request: Request) -> Response | None:
        parsed_url = urllib.parse.urlsplit(request.path)
        raw_path = parsed_url.path
        params = urllib.parse.parse_qs(parsed_url.query)

        if raw_path == "/ws":
            return None  # Continuar con el handshake WebSocket

        # --- API del Panel Host ---
        if raw_path == "/api/qr" and request.method == "GET":
            data_val = params.get("data", [""])[0]
            if not data_val or len(data_val) > 512:
                return _make_json_response(400, "Bad Request", {"error": "Parámetro 'data' inválido."})
            return _make_svg_response(render_qr_svg(data_val))

        if raw_path == "/api/info" and request.method == "GET":
            override_ip = params.get("ip", [None])[0]
            return _make_json_response(200, "OK", _build_info(override_ip=override_ip))

        if raw_path == "/api/slots":
            if session_manager is None:
                return _make_json_response(503, "Service Unavailable", {"error": "Gestor de slots no disponible."})

            override_ip = params.get("ip", [None])[0]
            local_ips = detect_local_ips()
            primary_ip = override_ip if override_ip in local_ips else get_primary_local_ip(local_ips)
            wport = web_port_getter() if web_port_getter is not None else None

            if request.method == "GET":
                return _make_json_response(
                    200,
                    "OK",
                    {
                        "max_slots": session_manager.max_slots,
                        "slots": session_manager.list_slots(host_ip=primary_ip, web_port=wport),
                    },
                )

            if request.method == "POST":
                action = params.get("action", [""])[0].lower()
                if action == "cleanup":
                    removed = await session_manager.remove_disconnected_slots()
                    return _make_json_response(
                        200,
                        "OK",
                        {
                            "removed": removed,
                            "slots": session_manager.list_slots(host_ip=primary_ip, web_port=wport),
                            "max_slots": session_manager.max_slots,
                        },
                    )

                try:
                    profile = parse_profile_str(params.get("profile", ["auto"])[0])
                    raw_target = params.get("target", [None])[0]
                    if raw_target is not None:
                        target = int(raw_target)
                        created_slots = await session_manager.ensure_slot_count(target_count=target, profile=profile)
                    else:
                        raw_count = params.get("count", ["1"])[0]
                        count = int(raw_count)
                        created_slots = await session_manager.create_slots_bulk(count=count, profile=profile)
                except SlotLimitError as exc:
                    return _make_json_response(409, "Conflict", {"error": str(exc)})
                except SlotProfileError as exc:
                    return _make_json_response(409, "Conflict", {"error": str(exc)})
                except (ValueError, OSError, RuntimeError) as exc:
                    return _make_json_response(400, "Bad Request", {"error": str(exc)})

                return _make_json_response(
                    201 if created_slots else 200,
                    "Created" if created_slots else "OK",
                    {
                        "created": [s.to_dict(host_ip=primary_ip, web_port=wport) for s in created_slots],
                        "slots": session_manager.list_slots(host_ip=primary_ip, web_port=wport),
                        "max_slots": session_manager.max_slots,
                    },
                )

            return _make_text_response(405, "Method Not Allowed", "Método no permitido.")

        match = _SLOT_ID_ROUTE.match(raw_path)
        if match is not None:
            if session_manager is None:
                return _make_json_response(503, "Service Unavailable", {"error": "Gestor de slots no disponible."})

            slot_id = int(match.group(1))
            override_ip = params.get("ip", [None])[0]
            local_ips = detect_local_ips()
            primary_ip = override_ip if override_ip in local_ips else get_primary_local_ip(local_ips)
            wport = web_port_getter() if web_port_getter is not None else None

            if request.method == "DELETE":
                try:
                    await session_manager.remove_slot(slot_id)
                except SlotNotFoundError as exc:
                    return _make_json_response(404, "Not Found", {"error": str(exc)})
                return _make_json_response(
                    200,
                    "OK",
                    {
                        "removed": slot_id,
                        "slots": session_manager.list_slots(host_ip=primary_ip, web_port=wport),
                    },
                )

            if request.method in ("PATCH", "POST"):
                action = params.get("action", [""])[0].lower()
                raw_profile = params.get("profile", [None])[0]
                try:
                    if action == "reset":
                        updated = await session_manager.reset_slot(slot_id)
                    elif raw_profile is not None:
                        profile = parse_profile_str(raw_profile)
                        if profile is None:
                            return _make_json_response(400, "Bad Request", {"error": "Especifica xbox o ds4."})
                        updated = await session_manager.set_slot_profile(slot_id, profile)
                    else:
                        return _make_json_response(
                            400,
                            "Bad Request",
                            {"error": "Se requiere 'profile=xbox|ds4' o 'action=reset'."},
                        )
                except SlotNotFoundError as exc:
                    return _make_json_response(404, "Not Found", {"error": str(exc)})
                except (SlotProfileError, RuntimeError) as exc:
                    return _make_json_response(409, "Conflict", {"error": str(exc)})
                except ValueError as exc:
                    return _make_json_response(400, "Bad Request", {"error": str(exc)})

                return _make_json_response(
                    200,
                    "OK",
                    {
                        "slot": updated.to_dict(host_ip=primary_ip, web_port=wport),
                        "slots": session_manager.list_slots(host_ip=primary_ip, web_port=wport),
                    },
                )

            return _make_text_response(405, "Method Not Allowed", "Método no permitido.")

        # --- Descarga opcional de APK compilado ---
        if raw_path == "/download/app.apk" and request.method in ("GET", "HEAD"):
            apk_path = _find_apk_path()
            if apk_path is None:
                return _make_text_response(404, "Not Found", "APK aún no compilado.")
            data = apk_path.read_bytes()
            headers = Headers(
                [
                    ("Content-Type", "application/vnd.android.package-archive"),
                    ("Content-Disposition", f'attachment; filename="{apk_path.name}"'),
                    ("Content-Length", str(len(data))),
                    ("Cache-Control", "no-store"),
                ]
            )
            return Response(200, "OK", headers, b"" if request.method == "HEAD" else data)

        # --- Archivos estáticos de web-mvp/ ---
        if request.method not in ("GET", "HEAD"):
            return _make_text_response(405, "Method Not Allowed", "Método no permitido.")

        if raw_path == "/":
            rel_path = "index.html"
        elif raw_path in ("/host", "/host/"):
            rel_path = "host.html"
        else:
            rel_path = raw_path.lstrip("/")

        if "\x00" in rel_path:
            return _make_text_response(400, "Bad Request", "Ruta inválida.")

        candidate = (web_root / rel_path).resolve()
        if not candidate.is_relative_to(web_root):
            return _make_text_response(404, "Not Found", "Archivo no encontrado.")

        if not candidate.is_file():
            if raw_path == "/favicon.ico":
                return Response(204, "No Content", Headers([("Content-Length", "0")]), b"")
            return _make_text_response(404, "Not Found", "Archivo no encontrado.")

        data = candidate.read_bytes()
        headers = Headers(
            [
                ("Content-Type", _guess_content_type(candidate)),
                ("Content-Length", str(len(data))),
                ("Cache-Control", "no-store"),
            ]
        )
        body = b"" if request.method == "HEAD" else data
        return Response(200, "OK", headers, body)

    return process_request


async def run_server(
    host: str = "0.0.0.0",
    udp_port: int = 5555,
    web_port: int | None = 8080,
    web_dir: Path = DEFAULT_WEB_DIR,
    failsafe_timeout_s: float = 0.4,
    driver: VirtualGamepadDriver | None = None,
    simulate: bool = False,
    initial_slots: int = 1,
    max_slots: int = MAX_SLOTS,
    discovery_port: int | None = DISCOVERY_PORT,
    open_browser: bool = False,
    stop_event: asyncio.Event | None = None,
    ready_callback: Any | None = None,
) -> None:
    """Ejecuta el servidor multi-control UDP + HTTP/WebSocket + Discovery UDP."""
    session_manager = SessionManager(
        host=host,
        base_udp_port=udp_port,
        max_slots=max_slots,
        failsafe_timeout_s=failsafe_timeout_s,
        simulate=simulate,
    )

    actual_web_port: int | None = None
    actual_discovery_port: int | None = None
    discovery_transport: asyncio.DatagramTransport | None = None
    ws_server: Any | None = None
    event = stop_event if stop_event is not None else asyncio.Event()

    def _get_discovery_info() -> dict[str, Any]:
        local_ips = detect_local_ips()
        primary_ip = get_primary_local_ip(local_ips)
        return {
            "hostname": socket.gethostname(),
            "web_port": actual_web_port,
            "discovery_port": actual_discovery_port,
            "max_slots": session_manager.max_slots,
            "slots": session_manager.list_slots(host_ip=primary_ip, web_port=actual_web_port),
        }

    def _resolve_ws_slot(websocket: ServerConnection) -> ControllerSlot | None:
        raw_target = websocket.request.path if websocket.request is not None else "/ws"
        raw_param = _extract_slot_param_from_path(raw_target)
        if raw_param is not None and raw_param.lower() == "auto":
            for sid in sorted(session_manager.slots):
                if not session_manager.slots[sid].connected:
                    return session_manager.slots[sid]
            if session_manager.slots:
                return session_manager.slots[min(session_manager.slots)]
            return None
        if raw_param is not None:
            try:
                requested_id = int(raw_param)
            except ValueError:
                return None
            return session_manager.slots.get(requested_id)
        if session_manager.slots:
            first_id = min(session_manager.slots)
            return session_manager.slots[first_id]
        return None

    async def ws_handler(websocket: ServerConnection) -> None:
        slot = _resolve_ws_slot(websocket)
        if slot is None:
            await websocket.close(code=1008, reason="Requested slot does not exist")
            return

        remote = websocket.remote_address
        source = f"ws:{remote[0]}:{remote[1]}" if isinstance(remote, tuple) and len(remote) >= 2 else f"ws:{remote}"

        prev_ws = slot.active_ws
        slot.active_ws = websocket
        if prev_ws is not None and prev_ws is not websocket:
            logger.info("[Slot %d] Reemplazando cliente WebSocket previo por %s", slot.slot_id, source)
            try:
                await prev_ws.close(code=1000, reason="Replaced by newer controller")
            except Exception:
                pass

        slot.dispatcher.reset_input()
        logger.info("[Slot %d] Cliente WebSocket conectado: %s", slot.slot_id, source)
        try:
            async for message in websocket:
                if slot.active_ws is not websocket:
                    break
                if isinstance(message, (bytes, bytearray)):
                    slot.dispatcher.process_packet(message, source=source)
                else:
                    logger.debug("[Slot %d] Mensaje de texto WS ignorado de %s", slot.slot_id, source)
        except ConnectionClosed:
            pass
        finally:
            logger.info("[Slot %d] Cliente WebSocket desconectado: %s", slot.slot_id, source)
            if slot.active_ws is websocket:
                slot.active_ws = None
                slot.dispatcher.reset_input()

    try:
        # Crear slot inicial (usando `driver` externo si fue inyectado por tests)
        if driver is not None:
            first_slot = await session_manager.create_slot(slot_id=1, driver=driver)
        else:
            count = max(0, min(initial_slots, max_slots))
            created = await session_manager.create_slots_bulk(count) if count > 0 else []
            first_slot = created[0] if created else None

        loop = asyncio.get_running_loop()

        if discovery_port is not None:
            try:
                discovery_transport, _ = await loop.create_datagram_endpoint(
                    lambda: DiscoveryUDPProtocol(_get_discovery_info),
                    local_addr=(host, discovery_port),
                )
                dsock = discovery_transport.get_extra_info("sockname")
                actual_discovery_port = dsock[1] if dsock else discovery_port
            except OSError as exc:
                logger.warning("No se pudo abrir UDP discovery en puerto %s: %s", discovery_port, exc)

        if web_port is not None:
            if not web_dir.is_dir():
                raise FileNotFoundError(f"No se encontró el directorio web MVP: {web_dir}")
            ws_server = await serve(
                ws_handler,
                host=host,
                port=web_port,
                compression=None,
                process_request=make_http_request_handler(
                    web_dir=web_dir,
                    session_manager=session_manager,
                    web_port_getter=lambda: actual_web_port,
                    discovery_port_getter=lambda: actual_discovery_port,
                ),
            )
            if ws_server.sockets:
                actual_web_port = ws_server.sockets[0].getsockname()[1]
            else:
                actual_web_port = web_port

        local_ips = detect_local_ips()
        mode_label = "SIMULADO (--simulate)" if simulate or (driver is not None and driver.simulate) else "ViGEmBus"
        failsafe_ms = failsafe_timeout_s * 1000.0
        print_connection_banner(
            web_port=actual_web_port,
            udp_port=first_slot.udp_port if first_slot is not None else udp_port,
            local_ips=local_ips,
            mode_label=mode_label,
            failsafe_ms=failsafe_ms,
            discovery_port=actual_discovery_port,
            slot_count=len(session_manager.slots),
            max_slots=session_manager.max_slots,
        )

        if open_browser and actual_web_port is not None:
            host_url = f"http://localhost:{actual_web_port}/host"
            loop.call_soon(webbrowser.open, host_url)

        if ready_callback is not None:
            if first_slot is not None:
                udp_bound_addr = (
                    first_slot.udp_transport.get_extra_info("sockname")
                    if first_slot.udp_transport is not None
                    else (host, first_slot.udp_port)
                )
                ready_callback(
                    udp_bound_addr,
                    first_slot.udp_protocol,
                    first_slot.failsafe,
                    first_slot.parser,
                    first_slot.driver,
                    actual_web_port,
                    first_slot.dispatcher,
                )
            else:
                ready_callback(None, None, None, None, None, actual_web_port, None)

        await event.wait()
    finally:
        if ws_server is not None:
            ws_server.close()
            await ws_server.wait_closed()
        if discovery_transport is not None:
            discovery_transport.close()
        await session_manager.close_all()


async def run_udp_server(
    host: str = "0.0.0.0",
    port: int = 5555,
    failsafe_timeout_s: float = 0.4,
    driver: VirtualGamepadDriver | None = None,
    simulate: bool = False,
    stop_event: asyncio.Event | None = None,
    ready_callback: Any | None = None,
) -> None:
    """Compatibilidad con Fase 2: ejecuta únicamente el servidor UDP (sin HTTP/WS)."""

    def _adapter(bound_addr, protocol, failsafe, parser, active_driver, _web_port, _dispatcher) -> None:
        if ready_callback is not None:
            ready_callback(bound_addr, protocol, failsafe, parser, active_driver)

    await run_server(
        host=host,
        udp_port=port,
        web_port=None,
        discovery_port=None,
        failsafe_timeout_s=failsafe_timeout_s,
        driver=driver,
        simulate=simulate,
        stop_event=stop_event,
        ready_callback=_adapter if ready_callback is not None else None,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Servidor multi-control UDP + Web/WebSocket para phone-gamepad.")
    parser.add_argument(
        "--host",
        default="0.0.0.0",
        help="Dirección de escucha (por defecto: 0.0.0.0).",
    )
    parser.add_argument(
        "--port",
        "--udp-port",
        dest="udp_port",
        type=int,
        default=5555,
        help="Puerto UDP base (slot 1 = puerto, slot N = puerto + N - 1; por defecto: 5555).",
    )
    parser.add_argument(
        "--web-port",
        type=int,
        default=8080,
        help="Puerto HTTP + WebSocket para control web y Panel Host (por defecto: 8080).",
    )
    parser.add_argument(
        "--discovery-port",
        type=int,
        default=DISCOVERY_PORT,
        help=f"Puerto UDP para autodescubrimiento móvil (por defecto: {DISCOVERY_PORT}).",
    )
    parser.add_argument(
        "--slots",
        type=int,
        default=1,
        help=f"Cantidad inicial de controles/QRs a crear (1..{MAX_SLOTS}, por defecto: 1).",
    )
    parser.add_argument(
        "--max-slots",
        type=int,
        default=MAX_SLOTS,
        help=f"Máximo de controles simultáneos permitidos (por defecto: {MAX_SLOTS}).",
    )
    parser.add_argument(
        "--no-web",
        action="store_true",
        help="Desactiva el servidor HTTP/WebSocket y ejecuta solo UDP.",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="No abre automáticamente el Panel Host en el navegador de la PC.",
    )
    parser.add_argument(
        "--timeout-ms",
        type=int,
        default=400,
        help="Tiempo de inactividad en ms antes de activar failsafe (por defecto: 400).",
    )
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Ejecuta en modo simulado en memoria sin requerir ViGEmBus.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Habilita logs detallados de paquetes inválidos y fuera de orden.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.timeout_ms <= 0:
        print("[ERROR] --timeout-ms debe ser mayor que 0.", file=sys.stderr)
        return 1
    if args.max_slots < 1:
        print("[ERROR] --max-slots debe ser al menos 1.", file=sys.stderr)
        return 1
    if args.slots < 0 or args.slots > args.max_slots:
        print(f"[ERROR] --slots debe estar entre 0 y {args.max_slots}.", file=sys.stderr)
        return 1

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    try:
        asyncio.run(
            run_server(
                host=args.host,
                udp_port=args.udp_port,
                web_port=None if args.no_web else args.web_port,
                discovery_port=args.discovery_port,
                initial_slots=args.slots,
                max_slots=args.max_slots,
                failsafe_timeout_s=args.timeout_ms / 1000.0,
                simulate=args.simulate,
                open_browser=not args.no_browser and not args.no_web,
            )
        )
        return 0
    except ViGEmBusUnavailableError as exc:
        print(f"\n[ERROR] {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n[INFO] Servidor detenido por el usuario. Todos los mandos reseteados a neutro.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
