"""Pruebas unitarias y de integración para multi-control (hasta 10 slots), Panel Host y discovery UDP."""

from __future__ import annotations

import asyncio
import http.client
import json
import socket
import urllib.parse

import pytest

from discovery import DISCOVERY_MAGIC, DISCOVERY_PORT
from gamepad_driver import ButtonMask, GamepadProfile, GamepadState, XUSB_BUTTON
from main import DEFAULT_WEB_DIR, run_server
from packet_parser import pack_packet
from session_manager import (
    MAX_SLOTS,
    PING_MAGIC,
    PONG_MAGIC,
    SessionManager,
    SlotLimitError,
)


def _http_req(port: int, method: str, path: str) -> tuple[int, str, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request(method, path)
        resp = conn.getresponse()
        body = resp.read()
        return resp.status, resp.getheader("Content-Type", ""), body
    finally:
        conn.close()


def test_session_manager_up_to_10_slots_and_isolation() -> None:
    async def scenario() -> None:
        mgr = SessionManager(host="127.0.0.1", base_udp_port=0, max_slots=MAX_SLOTS, failsafe_timeout_s=0.35, simulate=True)
        try:
            created = await mgr.create_slots_bulk(10)
            assert len(created) == 10
            assert len(mgr.slots) == 10

            # Primeros 4 son Xbox 360; 5..10 se asignan automáticamente como DS4
            for i in range(1, 5):
                assert mgr.get_slot(i).driver.profile == GamepadProfile.XBOX360
            for i in range(5, 11):
                assert mgr.get_slot(i).driver.profile == GamepadProfile.DS4

            # Intentar crear un slot 11 falla con SlotLimitError
            with pytest.raises(SlotLimitError):
                await mgr.create_slot()

            # Aislamiento entre slot 1 y slot 2 + PING/PONG RTT
            slot1 = mgr.get_slot(1)
            slot2 = mgr.get_slot(2)
            client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            client.settimeout(1.0)
            try:
                client.sendto(PING_MAGIC + b"12345678", ("127.0.0.1", slot1.udp_port))
                pong, _ = await asyncio.to_thread(client.recvfrom, 64)
                assert pong == PONG_MAGIC + b"12345678"

                client.sendto(
                    pack_packet(
                        GamepadState(
                            profile=GamepadProfile.XBOX360,
                            buttons=int(ButtonMask.BTN_SOUTH),
                            seq=1,
                        )
                    ),
                    ("127.0.0.1", slot1.udp_port),
                )
                client.sendto(
                    pack_packet(
                        GamepadState(
                            profile=GamepadProfile.XBOX360,
                            buttons=int(ButtonMask.BTN_NORTH),
                            seq=1,
                        )
                    ),
                    ("127.0.0.1", slot2.udp_port),
                )
                await asyncio.sleep(0.05)

                assert slot1.driver.device.last_sent_report.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_A
                assert slot2.driver.device.last_sent_report.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_Y
                assert not (slot1.driver.device.last_sent_report.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_Y)

                # Mantener vivo slot 2 mientras slot 1 expira por failsafe
                await asyncio.sleep(0.22)
                client.sendto(
                    pack_packet(
                        GamepadState(
                            profile=GamepadProfile.XBOX360,
                            buttons=int(ButtonMask.BTN_NORTH),
                            seq=2,
                        )
                    ),
                    ("127.0.0.1", slot2.udp_port),
                )
                await asyncio.sleep(0.22)

                assert slot1.driver.device.last_sent_report.wButtons == 0
                assert slot2.driver.device.last_sent_report.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_Y
            finally:
                client.close()

            await mgr.remove_slot(5)
            assert len(mgr.slots) == 9
            recreated = await mgr.create_slot()
            assert recreated.slot_id == 5
        finally:
            await mgr.close_all()

    asyncio.run(scenario())


def test_host_panel_api_qr_and_udp_discovery() -> None:
    async def scenario() -> None:
        stop_event = asyncio.Event()
        ready = asyncio.Event()
        ctx: dict[str, object] = {}

        def on_ready(udp_addr, protocol, failsafe, parser, active_driver, web_port, dispatcher) -> None:
            ctx["web_port"] = web_port
            ready.set()

        server_task = asyncio.create_task(
            run_server(
                host="127.0.0.1",
                udp_port=0,
                web_port=0,
                web_dir=DEFAULT_WEB_DIR,
                discovery_port=0,
                simulate=True,
                initial_slots=1,
                max_slots=10,
                stop_event=stop_event,
                ready_callback=on_ready,
            )
        )

        try:
            await asyncio.wait_for(ready.wait(), timeout=2.0)
            web_port = int(ctx["web_port"])  # type: ignore[arg-type]

            # 1. HTML del Panel Host
            status, ctype, host_html = await asyncio.to_thread(_http_req, web_port, "GET", "/host")
            assert status == 200
            assert "text/html" in ctype
            assert b"host.js" in host_html

            # 2. Info inicial + puerto discovery real
            st_info, _, raw_info = await asyncio.to_thread(_http_req, web_port, "GET", "/api/info")
            assert st_info == 200
            info = json.loads(raw_info.decode("utf-8"))
            assert info["max_slots"] == 10
            assert len(info["slots"]) == 1
            disc_port = info["discovery_port"]
            assert isinstance(disc_port, int) and disc_port > 0

            # 3. Crear 4 controles más vía API (total 5 -> slot 5 es DS4)
            st_post, _, raw_post = await asyncio.to_thread(
                _http_req, web_port, "POST", "/api/slots?count=4&profile=auto"
            )
            assert st_post == 201
            post_data = json.loads(raw_post.decode("utf-8"))
            assert len(post_data["slots"]) == 5
            assert post_data["slots"][4]["profile"] == "ds4"

            # 4. Cambiar perfil de slot 2 a ds4 y resetear
            st_patch, _, raw_patch = await asyncio.to_thread(
                _http_req, web_port, "PATCH", "/api/slots/2?profile=ds4"
            )
            assert st_patch == 200
            assert json.loads(raw_patch.decode("utf-8"))["slot"]["profile"] == "ds4"

            st_rst, _, _ = await asyncio.to_thread(_http_req, web_port, "PATCH", "/api/slots/2?action=reset")
            assert st_rst == 200

            # 5. Generar QR SVG en /api/qr
            sample_url = urllib.parse.quote(f"http://localhost:{web_port}/?slot=2&udp=5556&profile=ds4", safe="")
            st_qr, ctype_qr, svg_bytes = await asyncio.to_thread(_http_req, web_port, "GET", f"/api/qr?data={sample_url}")
            assert st_qr == 200
            assert "svg" in ctype_qr
            assert b"<svg" in svg_bytes

            # 6. Eliminar slot 5
            st_del, _, raw_del = await asyncio.to_thread(_http_req, web_port, "DELETE", "/api/slots/5")
            assert st_del == 200
            assert len(json.loads(raw_del.decode("utf-8"))["slots"]) == 4

            # 6b. Preset ?target=6 (crea los 2 faltantes hasta llegar a 6)
            st_tgt, _, raw_tgt = await asyncio.to_thread(
                _http_req, web_port, "POST", "/api/slots?target=6&profile=auto"
            )
            assert st_tgt == 201
            tgt_data = json.loads(raw_tgt.decode("utf-8"))
            assert len(tgt_data["slots"]) == 6
            assert len(tgt_data["created"]) == 2

            # 6c. Campos transport / client_ip / connected_count en /api/info
            st_info2, _, raw_info2 = await asyncio.to_thread(_http_req, web_port, "GET", "/api/info")
            assert st_info2 == 200
            info2 = json.loads(raw_info2.decode("utf-8"))
            assert info2["connected_count"] == 0
            assert info2["slots"][0]["transport"] == "none"
            assert info2["slots"][0]["client_ip"] is None

            # 6d. Conectar cliente UDP al slot 1 y limpiar vacíos -> solo queda el slot 1
            keep_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                slot1_port = info2["slots"][0]["udp_port"]
                keep_sock.sendto(
                    pack_packet(GamepadState(profile=GamepadProfile.XBOX360, seq=1)),
                    ("127.0.0.1", slot1_port),
                )
                await asyncio.sleep(0.05)

                st_cln, _, raw_cln = await asyncio.to_thread(
                    _http_req, web_port, "POST", "/api/slots?action=cleanup"
                )
                assert st_cln == 200
                cln_data = json.loads(raw_cln.decode("utf-8"))
                assert [s["slot_id"] for s in cln_data["slots"]] == [1]
                assert cln_data["slots"][0]["transport"] == "udp"
                assert cln_data["slots"][0]["client_ip"] == "127.0.0.1"
            finally:
                keep_sock.close()

            # Volver a preset 4P para el chequeo de discovery UDP
            await asyncio.to_thread(_http_req, web_port, "POST", "/api/slots?target=4&profile=auto")

            # 7. Autodescubrimiento UDP
            udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            udp_sock.settimeout(1.0)
            try:
                udp_sock.sendto(DISCOVERY_MAGIC, ("127.0.0.1", disc_port))
                reply, _ = await asyncio.to_thread(udp_sock.recvfrom, 8192)
                disc_info = json.loads(reply.decode("utf-8"))
                assert disc_info["web_port"] == web_port
                assert len(disc_info["slots"]) == 4
            finally:
                udp_sock.close()
        finally:
            stop_event.set()
            await asyncio.wait_for(server_task, timeout=2.0)

    asyncio.run(scenario())


def test_discovery_port_constant() -> None:
    assert DISCOVERY_PORT == 5554
