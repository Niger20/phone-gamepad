"""Pruebas unitarias y de integración para la Fase 3 (discovery, HTTP estático y WebSocket)."""

from __future__ import annotations

import asyncio
import http.client
import urllib.parse

from websockets.asyncio.client import connect as ws_connect

from discovery import build_web_url, detect_local_ips, get_primary_local_ip, render_qr_ascii
from gamepad_driver import (
    DS4_BUTTONS,
    DS4_DPAD_DIRECTIONS,
    XUSB_BUTTON,
    ButtonMask,
    GamepadProfile,
    GamepadState,
    SimulatedVDS4Gamepad,
    VirtualGamepadDriver,
)
from main import DEFAULT_WEB_DIR, run_server
from packet_parser import pack_packet


def test_discovery_helpers() -> None:
    ips = detect_local_ips()
    for ip in ips:
        assert not ip.startswith("127.")
        assert not ip.startswith("169.254.")

    assert get_primary_local_ip([]) is None
    assert get_primary_local_ip(["10.0.0.5", "192.168.1.20"]) == "10.0.0.5"

    url = build_web_url("192.168.0.10", 8080)
    assert url == "http://192.168.0.10:8080/"

    qr_text = render_qr_ascii(url)
    assert len(qr_text.splitlines()) > 10


def _http_get(port: int, path: str) -> tuple[int, str, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read()
        ctype = resp.getheader("Content-Type", "")
        return resp.status, ctype, body
    finally:
        conn.close()


def test_http_static_and_websocket_integration() -> None:
    async def scenario() -> None:
        driver = VirtualGamepadDriver(initial_profile=GamepadProfile.XBOX360, simulate=True)
        stop_event = asyncio.Event()
        ready = asyncio.Event()
        ctx: dict[str, object] = {}

        def on_ready(udp_addr, protocol, failsafe, parser, active_driver, web_port, dispatcher) -> None:
            ctx["web_port"] = web_port
            ctx["failsafe"] = failsafe
            ctx["dispatcher"] = dispatcher
            ready.set()

        server_task = asyncio.create_task(
            run_server(
                host="127.0.0.1",
                udp_port=0,
                web_port=0,
                web_dir=DEFAULT_WEB_DIR,
                failsafe_timeout_s=0.4,
                driver=driver,
                stop_event=stop_event,
                ready_callback=on_ready,
            )
        )

        try:
            await asyncio.wait_for(ready.wait(), timeout=2.0)
            web_port = int(ctx["web_port"])  # type: ignore[arg-type]
            failsafe = ctx["failsafe"]
            dispatcher = ctx["dispatcher"]

            # 1. Archivos estáticos HTTP + bloqueo de path traversal
            status, ctype, html = await asyncio.to_thread(_http_get, web_port, "/")
            assert status == 200
            assert "text/html" in ctype
            assert b"gamepad.js" in html

            status_css, ctype_css, _ = await asyncio.to_thread(_http_get, web_port, "/styles.css")
            assert status_css == 200
            assert "text/css" in ctype_css

            status_js, ctype_js, js = await asyncio.to_thread(_http_get, web_port, "/gamepad.js")
            assert status_js == 200
            assert "javascript" in ctype_js
            assert b"0x4750" in js

            traversal_path = urllib.parse.quote("/../pc-server/main.py")
            status_trav, _, _ = await asyncio.to_thread(_http_get, web_port, traversal_path)
            assert status_trav == 404

            # 2. WebSocket binario Xbox 360 -> DS4 -> failsafe -> cierre WS
            ws_url = f"ws://127.0.0.1:{web_port}/ws"
            async with ws_connect(ws_url) as ws:
                xbox_pkt = pack_packet(
                    GamepadState(
                        profile=GamepadProfile.XBOX360,
                        buttons=int(ButtonMask.BTN_SOUTH | ButtonMask.BTN_LB),
                        lx=25000,
                        ly=12000,
                        lt=180,
                        rt=90,
                        seq=1,
                    )
                )
                await ws.send(xbox_pkt)
                await asyncio.sleep(0.05)

                assert dispatcher.packets_accepted == 1
                rep_xbox = driver.device.last_sent_report
                assert rep_xbox.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_A
                assert rep_xbox.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER
                assert (rep_xbox.sThumbLX, rep_xbox.sThumbLY) == (25000, 12000)

                # Cambio de perfil en caliente a DS4 por WebSocket
                ds4_pkt = pack_packet(
                    GamepadState(
                        profile=GamepadProfile.DS4,
                        buttons=int(ButtonMask.BTN_WEST | ButtonMask.DPAD_UP),
                        ly=32767,
                        seq=2,
                    )
                )
                await ws.send(ds4_pkt)
                await asyncio.sleep(0.05)

                assert driver.profile == GamepadProfile.DS4
                assert isinstance(driver.device, SimulatedVDS4Gamepad)
                rep_ds4 = driver.device.last_sent_report
                assert rep_ds4.wButtons & DS4_BUTTONS.DS4_BUTTON_SQUARE
                assert (rep_ds4.wButtons & 0x0F) == DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_NORTH
                assert rep_ds4.bThumbLY == 0

                # Dejar de enviar > 400 ms con WS aún abierto -> failsafe resetea a neutro
                await asyncio.sleep(0.55)
                assert failsafe.timeout_count == 1
                rep_neutro = driver.device.last_sent_report
                assert (rep_neutro.wButtons & ~0x0F) == 0
                assert (rep_neutro.wButtons & 0x0F) == DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_NONE
                assert (rep_neutro.bThumbLX, rep_neutro.bThumbLY) == (128, 128)

                # Enviar nuevo paquete con seq=0 (reconexión tras failsafe)
                await ws.send(
                    pack_packet(
                        GamepadState(
                            profile=GamepadProfile.DS4,
                            buttons=int(ButtonMask.BTN_NORTH),
                            seq=0,
                        )
                    )
                )
                await asyncio.sleep(0.05)
                assert driver.device.last_sent_report.wButtons & DS4_BUTTONS.DS4_BUTTON_TRIANGLE

            # Al cerrarse el último cliente WS, el mando se resetea inmediatamente (< 400 ms)
            await asyncio.sleep(0.05)
            rep_closed = driver.device.last_sent_report
            assert (rep_closed.wButtons & ~0x0F) == 0
            assert (rep_closed.bThumbLX, rep_closed.bThumbLY, rep_closed.bThumbRX, rep_closed.bThumbRY) == (
                128,
                128,
                128,
                128,
            )

            # 3. Sesión WS exclusiva: un segundo cliente reemplaza al primero y reinicia seq
            ws1 = await ws_connect(ws_url)
            ws2 = None
            try:
                await ws1.send(
                    pack_packet(
                        GamepadState(
                            profile=GamepadProfile.XBOX360,
                            buttons=int(ButtonMask.BTN_EAST),
                            seq=50,
                        )
                    )
                )
                await asyncio.sleep(0.04)
                assert driver.device.last_sent_report.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_B

                ws2 = await ws_connect(ws_url)
                await asyncio.sleep(0.05)
                assert ws1.close_code == 1000
                assert ws1.close_reason == "Replaced by newer controller"

                # El segundo cliente empieza en seq=1 y debe ser aceptado inmediatamente
                await ws2.send(
                    pack_packet(
                        GamepadState(
                            profile=GamepadProfile.XBOX360,
                            buttons=int(ButtonMask.BTN_SOUTH),
                            seq=1,
                        )
                    )
                )
                await asyncio.sleep(0.04)
                assert driver.device.last_sent_report.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_A
            finally:
                if ws2 is not None:
                    await ws2.close()
                await ws1.close()
        finally:
            stop_event.set()
            await asyncio.wait_for(server_task, timeout=2.0)
            driver.close()

    asyncio.run(scenario())
