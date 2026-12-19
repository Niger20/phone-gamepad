"""Codificador y decodificador binario del protocolo `phone-gamepad`.

Mantiene sincronía exacta con `protocol/spec.md`:
- Teléfono -> PC (16 bytes, Little-Endian, `<HBHhhhhBBB`, magic `0x4750`).
- PC -> Teléfono / Rumble (4 bytes, Little-Endian, `<HBB`, magic `0x524D`).
"""

from __future__ import annotations

import struct

from gamepad_driver import GamepadProfile, GamepadState

PACKET_FORMAT = "<HBHhhhhBBB"
PACKET_STRUCT = struct.Struct(PACKET_FORMAT)
PACKET_SIZE = PACKET_STRUCT.size  # 16 bytes
PACKET_MAGIC = 0x4750  # "GP"

RUMBLE_FORMAT = "<HBB"
RUMBLE_STRUCT = struct.Struct(RUMBLE_FORMAT)
RUMBLE_SIZE = RUMBLE_STRUCT.size  # 4 bytes
RUMBLE_MAGIC = 0x524D  # "RM"


class PacketParseError(ValueError):
    """Error lanzado cuando un datagrama recibido no cumple el protocolo."""


def parse_packet(data: bytes | bytearray | memoryview) -> GamepadState:
    """Decodifica un paquete binario de 16 bytes en `GamepadState`.

    Lanza `PacketParseError` si el tamaño, el `magic` o el `profile` no son válidos.
    """
    if len(data) != PACKET_SIZE:
        raise PacketParseError(
            f"Tamaño de paquete inválido: se esperaban {PACKET_SIZE} bytes, se recibieron {len(data)}."
        )

    magic, profile_raw, buttons, lx, ly, rx, ry, lt, rt, seq = PACKET_STRUCT.unpack(data)

    if magic != PACKET_MAGIC:
        raise PacketParseError(
            f"Magic inválido: se esperaba 0x{PACKET_MAGIC:04X}, se recibió 0x{magic:04X}."
        )

    try:
        profile = GamepadProfile(profile_raw)
    except ValueError as exc:
        raise PacketParseError(f"Perfil inválido: {profile_raw}.") from exc

    return GamepadState(
        profile=profile,
        buttons=buttons,
        lx=lx,
        ly=ly,
        rx=rx,
        ry=ry,
        lt=lt,
        rt=rt,
        seq=seq,
    )


def pack_packet(state: GamepadState) -> bytes:
    """Serializa un `GamepadState` en un paquete binario de 16 bytes."""
    try:
        return PACKET_STRUCT.pack(
            PACKET_MAGIC,
            int(state.profile),
            state.buttons,
            state.lx,
            state.ly,
            state.rx,
            state.ry,
            state.lt,
            state.rt,
            state.seq,
        )
    except struct.error as exc:
        raise ValueError(f"Campos fuera de rango al empaquetar estado: {exc}") from exc


def pack_rumble_packet(large_motor: int, small_motor: int) -> bytes:
    """Serializa el paquete de vibración PC -> Teléfono de 4 bytes."""
    if not (0 <= large_motor <= 255 and 0 <= small_motor <= 255):
        raise ValueError("Los motores de vibración deben estar en el rango 0..255.")
    return RUMBLE_STRUCT.pack(RUMBLE_MAGIC, large_motor, small_motor)


class StatefulPacketParser:
    """Parser con control de secuencia cíclico `seq` (0..255).

    Descarta paquetes duplicados (`delta == 0`) y paquetes atrasados
    (`delta > 128` en aritmética módulo 256).
    """

    def __init__(self) -> None:
        self._last_seq: int | None = None

    @property
    def last_seq(self) -> int | None:
        return self._last_seq

    def parse(self, data: bytes | bytearray | memoryview) -> GamepadState | None:
        """Valida un paquete y comprueba su orden de secuencia.

        - Lanza `PacketParseError` si el paquete está corrupto.
        - Retorna `None` si el paquete es duplicado o más viejo que el último aceptado.
        - Retorna `GamepadState` si es válido y en orden.
        """
        state = parse_packet(data)

        if self._last_seq is None:
            self._last_seq = state.seq
            return state

        delta = (state.seq - self._last_seq) & 0xFF
        if 1 <= delta <= 128:
            self._last_seq = state.seq
            return state

        return None

    def reset_sequence(self) -> None:
        """Reinicia el seguimiento de secuencia (por ejemplo, tras un timeout de failsafe)."""
        self._last_seq = None
