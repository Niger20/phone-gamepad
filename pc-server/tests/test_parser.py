"""Pruebas unitarias y de integración para protocolo, driver virtual, UDP y failsafe."""

from __future__ import annotations

import asyncio
import socket
import struct

import pytest

from failsafe import InputFailsafe
from gamepad_driver import (
    DS4_BUTTONS,
    DS4_DPAD_DIRECTIONS,
    DS4_SPECIAL_BUTTONS,
    XUSB_BUTTON,
    ButtonMask,
    GamepadProfile,
    GamepadState,
    SimulatedVDS4Gamepad,
    SimulatedVX360Gamepad,
    VirtualGamepadDriver,
    int16_to_ds4_x,
    int16_to_ds4_y,
)
from main import run_udp_server
from packet_parser import (
    PACKET_FORMAT,
    PACKET_MAGIC,
    PACKET_SIZE,
    RUMBLE_FORMAT,
    RUMBLE_MAGIC,
    RUMBLE_SIZE,
    PacketParseError,
    StatefulPacketParser,
    pack_packet,
    pack_rumble_packet,
    parse_packet,
)


def test_protocol_sizes() -> None:
    assert PACKET_FORMAT == "<HBHhhhhBBB"
    assert PACKET_SIZE == 16
    assert struct.calcsize(PACKET_FORMAT) == 16
    assert RUMBLE_FORMAT == "<HBB"
    assert RUMBLE_SIZE == 4
    assert struct.calcsize(RUMBLE_FORMAT) == 4


def test_parse_valid_xbox_and_ds4_packets() -> None:
    xbox_state = GamepadState(
        profile=GamepadProfile.XBOX360,
        buttons=int(ButtonMask.BTN_SOUTH | ButtonMask.BTN_RB | ButtonMask.DPAD_UP),
        lx=12345,
        ly=-23456,
        rx=-1,
        ry=32000,
        lt=128,
        rt=255,
        seq=42,
    )
    raw_xbox = pack_packet(xbox_state)
    assert len(raw_xbox) == 16
    assert raw_xbox[0:2] == b"PG"  # 0x4750 en little-endian
    assert parse_packet(raw_xbox) == xbox_state

    ds4_state = GamepadState(
        profile=GamepadProfile.DS4,
        buttons=int(ButtonMask.BTN_WEST | ButtonMask.BTN_EXTRA | ButtonMask.DPAD_LEFT),
        lx=-1000,
        ly=1000,
        rx=500,
        ry=-500,
        lt=0,
        rt=200,
        seq=255,
    )
    raw_ds4 = pack_packet(ds4_state)
    assert len(raw_ds4) == 16
    assert parse_packet(raw_ds4) == ds4_state


def test_int16_and_uint_boundaries() -> None:
    min_max = GamepadState(
        profile=GamepadProfile.XBOX360,
        buttons=0xFFFF,
        lx=-32768,
        ly=32767,
        rx=32767,
        ry=-32768,
        lt=0,
        rt=255,
        seq=255,
    )
    assert parse_packet(pack_packet(min_max)) == min_max

    zeros = GamepadState(
        profile=GamepadProfile.DS4,
        buttons=0x0000,
        lx=0,
        ly=0,
        rx=0,
        ry=0,
        lt=0,
        rt=0,
        seq=0,
    )
    assert parse_packet(pack_packet(zeros)) == zeros


def test_pack_rumble_packet() -> None:
    pkt = pack_rumble_packet(180, 75)
    assert len(pkt) == 4
    magic, large, small = struct.unpack(RUMBLE_FORMAT, pkt)
    assert magic == RUMBLE_MAGIC
    assert (large, small) == (180, 75)

    with pytest.raises(ValueError):
        pack_rumble_packet(256, 0)
    with pytest.raises(ValueError):
        pack_rumble_packet(0, -1)


@pytest.mark.parametrize(
    "bad_data",
    [
        b"",
        b"\x50\x47" + b"\x00" * 13,  # 15 bytes
        b"\x50\x47" + b"\x00" * 15,  # 17 bytes
        struct.pack(PACKET_FORMAT, 0x0000, 0, 0, 0, 0, 0, 0, 0, 0, 0),  # magic inválido
        struct.pack(PACKET_FORMAT, 0x5047, 0, 0, 0, 0, 0, 0, 0, 0, 0),  # endianness invertida
        struct.pack(PACKET_FORMAT, PACKET_MAGIC, 2, 0, 0, 0, 0, 0, 0, 0, 0),  # profile inválido
        struct.pack(PACKET_FORMAT, PACKET_MAGIC, 99, 0, 0, 0, 0, 0, 0, 0, 0),  # profile inválido
    ],
)
def test_corrupt_packets_raise(bad_data: bytes) -> None:
    with pytest.raises(PacketParseError):
        parse_packet(bad_data)


def test_sequence_tracker_ordering_and_wraparound() -> None:
    parser = StatefulPacketParser()

    def make_pkt(seq: int) -> bytes:
        return pack_packet(GamepadState(profile=GamepadProfile.XBOX360, seq=seq))

    # Primer paquete siempre aceptado aunque no sea 0
    assert parser.parse(make_pkt(250)) is not None
    assert parser.last_seq == 250

    # Duplicado descartado
    assert parser.parse(make_pkt(250)) is None

    # Avance normal y wrap-around 254 -> 255 -> 0 -> 1
    for seq in (254, 255, 0, 1):
        parsed = parser.parse(make_pkt(seq))
        assert parsed is not None
        assert parsed.seq == seq

    # Paquetes atrasados (incluyendo cruce de límite hacia atrás) descartados
    assert parser.parse(make_pkt(0)) is None
    assert parser.parse(make_pkt(255)) is None
    assert parser.last_seq == 1

    # Salto máximo permitido (+128) aceptado; paquete previo (-1) rechazado
    assert parser.parse(make_pkt(129)) is not None
    assert parser.parse(make_pkt(128)) is None

    # Reset permite reconexión limpia desde seq = 0
    parser.reset_sequence()
    assert parser.last_seq is None
    reconnected = parser.parse(make_pkt(0))
    assert reconnected is not None
    assert reconnected.seq == 0


def test_ds4_axis_conversion() -> None:
    # X: -32768 -> 0, 0 -> 128, 32767 -> 255
    assert int16_to_ds4_x(-32768) == 0
    assert int16_to_ds4_x(0) == 128
    assert int16_to_ds4_x(32767) == 255

    # Y invertido en DS4 HID: +32767 (arriba) -> 0, 0 -> 128, -32768 (abajo) -> 255
    assert int16_to_ds4_y(32767) == 0
    assert int16_to_ds4_y(0) == 128
    assert int16_to_ds4_y(-32768) == 255


def test_driver_xbox_mapping_and_reset() -> None:
    driver = VirtualGamepadDriver(initial_profile=GamepadProfile.XBOX360, simulate=True)
    assert isinstance(driver.device, SimulatedVX360Gamepad)

    state = GamepadState(
        profile=GamepadProfile.XBOX360,
        buttons=int(
            ButtonMask.BTN_SOUTH
            | ButtonMask.BTN_NORTH
            | ButtonMask.BTN_LB
            | ButtonMask.BTN_GUIDE
            | ButtonMask.DPAD_UP
            | ButtonMask.DPAD_DOWN  # debe cancelarse con UP
            | ButtonMask.DPAD_RIGHT
            | ButtonMask.BTN_EXTRA  # ignorado en Xbox
        ),
        lx=-32768,
        ly=32767,
        rx=1234,
        ry=-5678,
        lt=90,
        rt=250,
    )
    driver.apply_state(state)
    rep = driver.device.last_sent_report
    assert rep is not None
    assert rep.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_A
    assert rep.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_Y
    assert rep.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER
    assert rep.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_GUIDE
    assert rep.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT
    assert not (rep.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP)
    assert not (rep.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN)
    assert (rep.sThumbLX, rep.sThumbLY, rep.sThumbRX, rep.sThumbRY) == (-32768, 32767, 1234, -5678)
    assert (rep.bLeftTrigger, rep.bRightTrigger) == (90, 250)

    driver.reset()
    rep_reset = driver.device.last_sent_report
    assert rep_reset is not None
    assert rep_reset.wButtons == 0
    assert (rep_reset.sThumbLX, rep_reset.sThumbLY, rep_reset.sThumbRX, rep_reset.sThumbRY) == (0, 0, 0, 0)
    assert (rep_reset.bLeftTrigger, rep_reset.bRightTrigger) == (0, 0)
    driver.close()


def test_driver_ds4_hot_switch_dpad_and_axes() -> None:
    driver = VirtualGamepadDriver(initial_profile=GamepadProfile.XBOX360, simulate=True)

    state = GamepadState(
        profile=GamepadProfile.DS4,
        buttons=int(
            ButtonMask.BTN_SOUTH
            | ButtonMask.BTN_GUIDE
            | ButtonMask.BTN_EXTRA
            | ButtonMask.DPAD_UP
            | ButtonMask.DPAD_LEFT
        ),
        lx=32767,
        ly=32767,  # arriba -> 0 en DS4 HID
        rx=-32768,
        ry=-32768,  # abajo -> 255 en DS4 HID
        lt=100,
        rt=200,
    )
    driver.apply_state(state)
    assert driver.profile == GamepadProfile.DS4
    assert isinstance(driver.device, SimulatedVDS4Gamepad)

    rep = driver.device.last_sent_report
    assert rep is not None
    assert rep.wButtons & DS4_BUTTONS.DS4_BUTTON_CROSS
    assert (rep.wButtons & 0x0F) == DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_NORTHWEST
    assert rep.bSpecial & DS4_SPECIAL_BUTTONS.DS4_SPECIAL_BUTTON_PS
    assert rep.bSpecial & DS4_SPECIAL_BUTTONS.DS4_SPECIAL_BUTTON_TOUCHPAD
    assert (rep.bThumbLX, rep.bThumbLY, rep.bThumbRX, rep.bThumbRY) == (255, 0, 0, 255)
    assert (rep.bTriggerL, rep.bTriggerR) == (100, 200)

    driver.reset()
    rep_reset = driver.device.last_sent_report
    assert rep_reset is not None
    assert (rep_reset.wButtons & ~0x0F) == 0
    assert (rep_reset.wButtons & 0x0F) == DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_NONE
    assert rep_reset.bSpecial == 0
    assert (rep_reset.bThumbLX, rep_reset.bThumbLY, rep_reset.bThumbRX, rep_reset.bThumbRY) == (128, 128, 128, 128)
    assert (rep_reset.bTriggerL, rep_reset.bTriggerR) == (0, 0)
    driver.close()


def test_failsafe_deterministic_clock() -> None:
    now = [0.0]
    resets = 0

    def on_timeout() -> None:
        nonlocal resets
        resets += 1

    fs = InputFailsafe(on_timeout=on_timeout, timeout_s=0.4, clock=lambda: now[0])
    assert not fs.check_now()

    fs.touch()
    now[0] = 0.399
    assert not fs.check_now()
    assert resets == 0

    now[0] = 0.4  # Exactamente en el límite, aún no supera > 400 ms
    assert not fs.check_now()

    now[0] = 0.401
    assert fs.check_now()
    assert resets == 1
    assert not fs.is_active

    # No debe disparar repetidamente sin nueva actividad
    now[0] = 2.0
    assert not fs.check_now()
    assert resets == 1


def test_udp_server_and_failsafe_integration() -> None:
    async def scenario() -> None:
        driver = VirtualGamepadDriver(initial_profile=GamepadProfile.XBOX360, simulate=True)
        stop_event = asyncio.Event()
        ready = asyncio.Event()
        ctx: dict[str, object] = {}

        def on_ready(bound_addr, protocol, failsafe, parser, active_driver) -> None:
            ctx["port"] = bound_addr[1]
            ctx["protocol"] = protocol
            ctx["failsafe"] = failsafe
            ctx["parser"] = parser
            ready.set()

        server_task = asyncio.create_task(
            run_udp_server(
                host="127.0.0.1",
                port=0,
                failsafe_timeout_s=0.4,
                driver=driver,
                stop_event=stop_event,
                ready_callback=on_ready,
            )
        )

        await asyncio.wait_for(ready.wait(), timeout=2.0)
        port = ctx["port"]
        protocol = ctx["protocol"]
        failsafe = ctx["failsafe"]

        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            active_pkt = pack_packet(
                GamepadState(
                    profile=GamepadProfile.XBOX360,
                    buttons=int(ButtonMask.BTN_SOUTH | ButtonMask.BTN_EAST),
                    lx=30000,
                    ly=-15000,
                    lt=255,
                    rt=128,
                    seq=10,
                )
            )
            client.sendto(active_pkt, ("127.0.0.1", port))
            await asyncio.sleep(0.05)

            assert protocol.packets_accepted == 1
            rep = driver.device.last_sent_report
            assert rep.wButtons != 0
            assert rep.sThumbLX == 30000
            assert rep.bLeftTrigger == 255

            # Esperar 200 ms y enviar paquete corrupto y paquete viejo (seq=9):
            # NO deben refrescar el failsafe ni alterar el estado.
            await asyncio.sleep(0.2)
            client.sendto(b"BAD_PACKET_DATA!", ("127.0.0.1", port))
            client.sendto(
                pack_packet(GamepadState(profile=GamepadProfile.XBOX360, seq=9)),
                ("127.0.0.1", port),
            )
            await asyncio.sleep(0.32)  # Total > 520 ms desde el único paquete válido

            assert protocol.packets_invalid == 1
            assert protocol.packets_dropped_seq == 1
            assert failsafe.timeout_count == 1
            rep_after = driver.device.last_sent_report
            assert rep_after.wButtons == 0
            assert (rep_after.sThumbLX, rep_after.sThumbLY, rep_after.bLeftTrigger, rep_after.bRightTrigger) == (
                0,
                0,
                0,
                0,
            )

            # Tras failsafe, un cliente que reconecta desde seq=0 debe ser aceptado
            reconnect_pkt = pack_packet(
                GamepadState(
                    profile=GamepadProfile.XBOX360,
                    buttons=int(ButtonMask.BTN_NORTH),
                    seq=0,
                )
            )
            client.sendto(reconnect_pkt, ("127.0.0.1", port))
            await asyncio.sleep(0.05)
            assert protocol.packets_accepted == 2
            assert driver.device.last_sent_report.wButtons & XUSB_BUTTON.XUSB_GAMEPAD_Y
        finally:
            client.close()
            stop_event.set()
            await asyncio.wait_for(server_task, timeout=2.0)
            driver.close()

    asyncio.run(scenario())
