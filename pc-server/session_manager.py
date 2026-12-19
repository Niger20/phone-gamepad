"""Gestor multi-control (hasta 10 slots independientes) para `phone-gamepad` (Fase 4).

Cada slot posee su propio driver virtual (`ViGEmBus` o simulado), parser de
secuencia `seq`, watchdog `InputFailsafe` (`400 ms`), socket UDP dedicado y
sesión WebSocket exclusiva.
"""

from __future__ import annotations

import asyncio
import logging
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Callable

from discovery import build_slot_url
from failsafe import InputFailsafe
from gamepad_driver import GamepadProfile, VirtualGamepadDriver
from packet_parser import PacketParseError, StatefulPacketParser

logger = logging.getLogger("phone_gamepad.sessions")

MAX_SLOTS = 10
MAX_XBOX_SLOTS = 4  # Límite nativo de XInput en Windows

PING_MAGIC = b"GPPING"
PONG_MAGIC = b"GPPONG"


class SlotLimitError(RuntimeError):
    """Se lanza al intentar crear más controles que `max_slots`."""


class SlotNotFoundError(KeyError):
    """Se lanza al operar sobre un slot inexistente."""


class SlotProfileError(RuntimeError):
    """Se lanza cuando el perfil solicitado no puede instanciarse (ej. >4 Xbox 360)."""


class PacketInputDispatcher:
    """Núcleo compartido entre UDP y WebSocket para aplicar estado y gestionar el failsafe."""

    def __init__(
        self,
        driver: VirtualGamepadDriver,
        parser: StatefulPacketParser,
        failsafe: InputFailsafe,
    ) -> None:
        self.driver = driver
        self.parser = parser
        self.failsafe = failsafe

        self.packets_accepted = 0
        self.packets_dropped_seq = 0
        self.packets_invalid = 0
        self.last_source: str | None = None

    def process_packet(self, data: bytes | bytearray, source: str) -> bool:
        """Valida un paquete binario de 16 bytes y lo aplica al mando virtual si procede."""
        try:
            state = self.parser.parse(data)
        except PacketParseError as exc:
            self.packets_invalid += 1
            logger.debug("Paquete inválido de %s: %s", source, exc)
            return False

        if state is None:
            self.packets_dropped_seq += 1
            logger.debug("Paquete duplicado o fuera de orden de %s", source)
            return False

        self.driver.apply_state(state)
        self.failsafe.touch()
        self.packets_accepted += 1
        self.last_source = source
        return True

    def reset_input(self) -> None:
        """Resetea inmediatamente el mando virtual y el seguimiento de secuencia."""
        self.driver.reset()
        self.parser.reset_sequence()


class GamepadUDPProtocol(asyncio.DatagramProtocol):
    """Protocolo UDP de un slot: soporta pings RTT (`GPPING`) y paquetes de 16 bytes."""

    def __init__(
        self,
        driver: VirtualGamepadDriver | PacketInputDispatcher,
        parser: StatefulPacketParser | None = None,
        failsafe: InputFailsafe | None = None,
    ) -> None:
        if isinstance(driver, PacketInputDispatcher):
            self.dispatcher = driver
        else:
            if parser is None or failsafe is None:
                raise ValueError("parser y failsafe son obligatorios cuando no se pasa un PacketInputDispatcher.")
            self.dispatcher = PacketInputDispatcher(driver, parser, failsafe)

        self.driver = self.dispatcher.driver
        self.parser = self.dispatcher.parser
        self.failsafe = self.dispatcher.failsafe
        self.transport: asyncio.DatagramTransport | None = None
        self.last_client_addr: tuple[str, int] | None = None

    @property
    def packets_accepted(self) -> int:
        return self.dispatcher.packets_accepted

    @property
    def packets_dropped_seq(self) -> int:
        return self.dispatcher.packets_dropped_seq

    @property
    def packets_invalid(self) -> int:
        return self.dispatcher.packets_invalid

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if data.startswith(PING_MAGIC) and self.transport is not None:
            self.transport.sendto(PONG_MAGIC + data[len(PING_MAGIC) :], addr)
            return

        if self.dispatcher.process_packet(data, source=f"udp:{addr[0]}:{addr[1]}"):
            self.last_client_addr = addr

    def error_received(self, exc: Exception) -> None:
        logger.warning("Error UDP en socket: %s", exc)


def profile_to_str(profile: GamepadProfile) -> str:
    return "ds4" if profile == GamepadProfile.DS4 else "xbox"


def parse_profile_str(value: str | None) -> GamepadProfile | None:
    if value is None or value == "" or value.lower() == "auto":
        return None
    normalized = value.strip().lower()
    if normalized in ("xbox", "xbox360", "x360", "0"):
        return GamepadProfile.XBOX360
    if normalized in ("ds4", "ps", "ps4", "playstation", "dualshock4", "1"):
        return GamepadProfile.DS4
    raise ValueError(f"Perfil desconocido: {value!r}")


@dataclass
class ControllerSlot:
    """Representa un control virtual independiente (slot 1..10)."""

    slot_id: int
    udp_port: int
    driver: VirtualGamepadDriver
    parser: StatefulPacketParser
    failsafe: InputFailsafe
    dispatcher: PacketInputDispatcher
    owns_driver: bool = True
    udp_transport: asyncio.DatagramTransport | None = None
    udp_protocol: GamepadUDPProtocol | None = None
    active_ws: Any | None = field(default=None, repr=False)

    @property
    def connected(self) -> bool:
        return self.active_ws is not None or self.failsafe.is_active

    @property
    def transport(self) -> str:
        if self.active_ws is not None:
            return "web"
        if self.failsafe.is_active and (self.dispatcher.last_source or "").startswith("udp:"):
            return "udp"
        return "none"

    @property
    def client_ip(self) -> str | None:
        if self.active_ws is not None:
            remote = getattr(self.active_ws, "remote_address", None)
            if isinstance(remote, tuple) and remote:
                return str(remote[0])
        if self.failsafe.is_active and self.dispatcher.last_source:
            parts = self.dispatcher.last_source.split(":")
            if len(parts) >= 2:
                return parts[1]
        return None

    def to_dict(self, host_ip: str | None = None, web_port: int | None = None) -> dict[str, Any]:
        profile_name = profile_to_str(self.driver.profile)
        url = (
            build_slot_url(host_ip, web_port, self.slot_id, self.udp_port, profile_name)
            if host_ip and web_port is not None
            else None
        )
        qr_svg_url = f"/api/qr?{urllib.parse.urlencode({'data': url})}" if url else None
        return {
            "slot_id": self.slot_id,
            "profile": profile_name,
            "profile_id": int(self.driver.profile),
            "udp_port": self.udp_port,
            "connected": self.connected,
            "ws_connected": self.active_ws is not None,
            "transport": self.transport,
            "client_ip": self.client_ip,
            "last_source": self.dispatcher.last_source,
            "packets_accepted": self.dispatcher.packets_accepted,
            "packets_dropped_seq": self.dispatcher.packets_dropped_seq,
            "packets_invalid": self.dispatcher.packets_invalid,
            "failsafe_count": self.failsafe.timeout_count,
            "url": url,
            "qr_svg_url": qr_svg_url,
        }


class SessionManager:
    """Administra la creación, cambio de perfil, reset y cierre de hasta `max_slots` controles."""

    def __init__(
        self,
        host: str = "0.0.0.0",
        base_udp_port: int = 5555,
        max_slots: int = MAX_SLOTS,
        failsafe_timeout_s: float = 0.4,
        simulate: bool = False,
        driver_factory: Callable[[GamepadProfile], VirtualGamepadDriver] | None = None,
    ) -> None:
        if max_slots < 1:
            raise ValueError("max_slots debe ser al menos 1.")
        self.host = host
        self.base_udp_port = base_udp_port
        self.max_slots = max_slots
        self.failsafe_timeout_s = failsafe_timeout_s
        self.simulate = simulate
        self._driver_factory = driver_factory
        self.slots: dict[int, ControllerSlot] = {}

    def _choose_next_slot_id(self) -> int:
        for slot_id in range(1, self.max_slots + 1):
            if slot_id not in self.slots:
                return slot_id
        raise SlotLimitError(f"Límite máximo alcanzado ({self.max_slots} controles simultáneos).")

    def _choose_auto_profile(self) -> GamepadProfile:
        xbox_count = sum(1 for slot in self.slots.values() if slot.driver.profile == GamepadProfile.XBOX360)
        return GamepadProfile.XBOX360 if xbox_count < MAX_XBOX_SLOTS else GamepadProfile.DS4

    def _instantiate_driver(self, profile: GamepadProfile) -> VirtualGamepadDriver:
        try:
            if self._driver_factory is not None:
                return self._driver_factory(profile)
            return VirtualGamepadDriver(initial_profile=profile, simulate=self.simulate)
        except RuntimeError as exc:
            if "VIGEM_ERROR_NO_FREE_SLOT" in str(exc):
                raise SlotProfileError(
                    "Windows XInput admite hasta 4 controles Xbox 360 simultáneos; "
                    "usa DualShock 4 para controles adicionales."
                ) from exc
            raise

    def get_slot(self, slot_id: int) -> ControllerSlot:
        slot = self.slots.get(slot_id)
        if slot is None:
            raise SlotNotFoundError(f"No existe el control {slot_id}.")
        return slot

    def list_slots(self, host_ip: str | None = None, web_port: int | None = None) -> list[dict[str, Any]]:
        return [
            self.slots[slot_id].to_dict(host_ip=host_ip, web_port=web_port)
            for slot_id in sorted(self.slots)
        ]

    async def create_slot(
        self,
        slot_id: int | None = None,
        profile: GamepadProfile | None = None,
        driver: VirtualGamepadDriver | None = None,
    ) -> ControllerSlot:
        if len(self.slots) >= self.max_slots:
            raise SlotLimitError(f"Límite máximo alcanzado ({self.max_slots} controles simultáneos).")

        chosen_id = self._choose_next_slot_id() if slot_id is None else slot_id
        if chosen_id < 1 or chosen_id > self.max_slots:
            raise ValueError(f"slot_id debe estar entre 1 y {self.max_slots}.")
        if chosen_id in self.slots:
            raise SlotLimitError(f"El control {chosen_id} ya existe.")

        chosen_profile = self._choose_auto_profile() if profile is None else profile
        owns_driver = driver is None
        active_driver = driver if driver is not None else self._instantiate_driver(chosen_profile)

        parser = StatefulPacketParser()
        dispatcher: PacketInputDispatcher | None = None

        def handle_failsafe_timeout() -> None:
            logger.info(
                "[Slot %d] Failsafe activado (> %.0f ms sin paquetes válidos): reseteando mando a neutro.",
                chosen_id,
                self.failsafe_timeout_s * 1000.0,
            )
            if dispatcher is not None:
                dispatcher.reset_input()
            else:
                active_driver.reset()
                parser.reset_sequence()

        failsafe = InputFailsafe(
            on_timeout=handle_failsafe_timeout,
            timeout_s=self.failsafe_timeout_s,
        )
        dispatcher = PacketInputDispatcher(active_driver, parser, failsafe)

        target_port = 0 if self.base_udp_port == 0 else self.base_udp_port + chosen_id - 1
        loop = asyncio.get_running_loop()
        transport: asyncio.DatagramTransport | None = None
        try:
            transport, protocol = await loop.create_datagram_endpoint(
                lambda: GamepadUDPProtocol(dispatcher),
                local_addr=(self.host, target_port),
            )
        except Exception:
            if owns_driver:
                active_driver.close()
            raise

        sockname = transport.get_extra_info("sockname")
        actual_port = sockname[1] if sockname else target_port
        failsafe.start()

        slot = ControllerSlot(
            slot_id=chosen_id,
            udp_port=actual_port,
            driver=active_driver,
            parser=parser,
            failsafe=failsafe,
            dispatcher=dispatcher,
            owns_driver=owns_driver,
            udp_transport=transport,
            udp_protocol=protocol,  # type: ignore[arg-type]
        )
        self.slots[chosen_id] = slot
        logger.info(
            "Slot %d creado (%s) en UDP %d",
            chosen_id,
            profile_to_str(active_driver.profile),
            actual_port,
        )
        return slot

    async def create_slots_bulk(
        self,
        count: int,
        profile: GamepadProfile | None = None,
    ) -> list[ControllerSlot]:
        if count < 1:
            raise ValueError("count debe ser al menos 1.")
        available = self.max_slots - len(self.slots)
        if count > available:
            raise SlotLimitError(
                f"Solo hay {available} espacios libres (máximo {self.max_slots} controles)."
            )
        created: list[ControllerSlot] = []
        for _ in range(count):
            created.append(await self.create_slot(profile=profile))
        return created

    async def ensure_slot_count(
        self,
        target_count: int,
        profile: GamepadProfile | None = None,
    ) -> list[ControllerSlot]:
        """Asegura al menos `target_count` controles activos creando únicamente los faltantes."""
        if target_count < 1 or target_count > self.max_slots:
            raise ValueError(f"target debe estar entre 1 y {self.max_slots}.")
        missing = target_count - len(self.slots)
        if missing <= 0:
            return []
        return await self.create_slots_bulk(count=missing, profile=profile)

    async def remove_disconnected_slots(self) -> list[int]:
        """Elimina todos los controles que no tengan ningún teléfono conectado."""
        removed: list[int] = []
        for slot_id in sorted(list(self.slots.keys())):
            slot = self.slots.get(slot_id)
            if slot is not None and not slot.connected:
                await self.remove_slot(slot_id)
                removed.append(slot_id)
        return removed

    async def set_slot_profile(self, slot_id: int, profile: GamepadProfile) -> ControllerSlot:
        slot = self.get_slot(slot_id)
        try:
            slot.driver.set_profile(profile)
        except RuntimeError as exc:
            if "VIGEM_ERROR_NO_FREE_SLOT" in str(exc):
                raise SlotProfileError(
                    "Windows XInput admite hasta 4 controles Xbox 360 simultáneos; "
                    "usa DualShock 4 para controles adicionales."
                ) from exc
            raise
        slot.parser.reset_sequence()
        return slot

    async def reset_slot(self, slot_id: int) -> ControllerSlot:
        slot = self.get_slot(slot_id)
        slot.dispatcher.reset_input()
        return slot

    async def remove_slot(self, slot_id: int) -> None:
        slot = self.slots.pop(slot_id, None)
        if slot is None:
            raise SlotNotFoundError(f"No existe el control {slot_id}.")

        await slot.failsafe.stop()
        ws = slot.active_ws
        slot.active_ws = None
        if ws is not None:
            try:
                await ws.close(code=1000, reason="Slot removed by host")
            except Exception:
                pass
        if slot.udp_transport is not None:
            slot.udp_transport.close()
            slot.udp_transport = None
        if slot.owns_driver:
            slot.driver.close()
        else:
            slot.driver.reset()
        logger.info("Slot %d eliminado.", slot_id)

    async def close_all(self) -> None:
        for slot_id in sorted(list(self.slots.keys())):
            await self.remove_slot(slot_id)
