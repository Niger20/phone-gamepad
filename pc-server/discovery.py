"""Detección dinámica de red local, autodescubrimiento UDP y generación de QR (Fases 3 y 4)."""

from __future__ import annotations

import asyncio
import io
import ipaddress
import json
import socket
import urllib.parse
from typing import Any, Callable

import qrcode
import qrcode.image.svg

DISCOVERY_PORT = 5554
DISCOVERY_MAGIC = b"PHONE_GAMEPAD_DISCOVER"


def _ip_priority(ip_str: str) -> tuple[int, str]:
    """Prioriza rangos LAN típicos (192.168.x.x -> 10.x.x.x -> 172.16-31.x.x -> otros)."""
    if ip_str.startswith("192.168."):
        return (0, ip_str)
    if ip_str.startswith("10."):
        return (1, ip_str)
    try:
        addr = ipaddress.IPv4Address(ip_str)
        if addr in ipaddress.IPv4Network("172.16.0.0/12"):
            return (2, ip_str)
    except ValueError:
        pass
    return (3, ip_str)


def detect_local_ips() -> list[str]:
    """Detecta dinámicamente direcciones IPv4 de red local sin IPs fijas quemadas."""
    ips: set[str] = set()
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            addr = str(info[4][0])
            if not addr.startswith("127.") and not addr.startswith("169.254."):
                ips.add(addr)
    except OSError:
        pass
    return sorted(ips, key=_ip_priority)


def get_primary_local_ip(ips: list[str] | None = None) -> str | None:
    """Retorna la dirección LAN más probable para emparejar dispositivos en la misma red."""
    candidates = detect_local_ips() if ips is None else ips
    return candidates[0] if candidates else None


def build_web_url(host_ip: str, web_port: int) -> str:
    """Construye la URL HTTP base del prototipo web móvil."""
    return f"http://{host_ip}:{web_port}/"


def build_slot_url(
    host_ip: str,
    web_port: int,
    slot_id: int,
    udp_port: int,
    profile: str,
) -> str:
    """Construye la URL unificada de QR para navegador web y app Flutter."""
    query = urllib.parse.urlencode(
        {
            "slot": slot_id,
            "udp": udp_port,
            "profile": profile,
        }
    )
    return f"http://{host_ip}:{web_port}/?{query}"


def render_qr_ascii(data: str) -> str:
    """Renderiza un código QR compacto en texto ASCII/Unicode apto para consola."""
    qr = qrcode.QRCode(border=1)
    qr.add_data(data)
    qr.make(fit=True)
    buf = io.StringIO()
    qr.print_ascii(out=buf, invert=True)
    return buf.getvalue()


def render_qr_svg(data: str) -> bytes:
    """Genera un código QR en formato SVG nítido para el Panel Host."""
    qr = qrcode.QRCode(border=2, box_size=10)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue()


class DiscoveryUDPProtocol(asyncio.DatagramProtocol):
    """Responde búsquedas UDP `PHONE_GAMEPAD_DISCOVER` de la app móvil en la red local."""

    def __init__(self, get_info_fn: Callable[[], dict[str, Any]]) -> None:
        self._get_info_fn = get_info_fn
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if not data.startswith(DISCOVERY_MAGIC) or self.transport is None:
            return
        payload = json.dumps(self._get_info_fn(), ensure_ascii=False).encode("utf-8")
        self.transport.sendto(payload, addr)


def print_connection_banner(
    web_port: int | None,
    udp_port: int,
    local_ips: list[str],
    mode_label: str,
    failsafe_ms: float,
    discovery_port: int | None = None,
    slot_count: int = 1,
    max_slots: int = 10,
) -> None:
    """Muestra en consola el estado del servidor, Panel Host, endpoints y QR de conexión."""
    print(f"=== Servidor phone-gamepad [{mode_label}] ===")
    disc_txt = f" | Discovery UDP: {discovery_port}" if discovery_port is not None else ""
    print(
        f"UDP base: puerto {udp_port} | Slots: {slot_count}/{max_slots}"
        f" | Failsafe: {failsafe_ms:.0f} ms{disc_txt}"
    )

    primary_ip = get_primary_local_ip(local_ips)

    if web_port is not None:
        print(f"Web + WebSocket: puerto {web_port} (ruta WS: /ws?slot=1..{max_slots})")
        print(f"Panel Host (generar hasta {max_slots} QRs): http://localhost:{web_port}/host")
        if primary_ip:
            qr_ips = local_ips[:2]
            if len(qr_ips) > 1:
                print("\nSe detectaron varias interfaces de red (ej. Wi-Fi y Hotspot de Windows).")
                print("Usa la URL/QR de la red a la que esté conectado tu teléfono:\n")
            for idx, ip in enumerate(qr_ips, start=1):
                url = build_web_url(ip, web_port)
                label = f"Interfaz {idx}: " if len(qr_ips) > 1 else "Abre o escanea desde tu teléfono (misma red Wi-Fi):\n  "
                print(f"{label}{url}\n")
                try:
                    print(render_qr_ascii(url))
                except UnicodeEncodeError:
                    print("(La consola actual no soporta bloques Unicode para mostrar el QR; usa la URL de arriba.)")
            if len(local_ips) > 2:
                others = ", ".join(build_web_url(ip, web_port) for ip in local_ips[2:])
                print(f"Otras interfaces detectadas: {others}")
        else:
            print(f"No se detectó IP LAN; prueba localmente en http://localhost:{web_port}/")
    else:
        if local_ips:
            print("Interfaces LAN detectadas:", ", ".join(f"{ip}:{udp_port}" for ip in local_ips))
        else:
            print("Interfaces LAN detectadas: ninguna (usa 'localhost' para pruebas locales)")
