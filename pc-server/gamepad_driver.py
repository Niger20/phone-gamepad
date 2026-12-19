"""Abstracción de mando virtual sobre ViGEmBus (Xbox 360 / DualShock 4).

Evita importar `vgamepad` en tiempo de carga porque `vgamepad/__init__.py`
conecta inmediatamente con el bus del kernel (`VBUS = VBus()`). En su lugar,
mantiene las constantes ABI exactas de XInput/DS4 (compatible 1:1 con
`vgamepad.api`) y realiza la importación real de `vgamepad` de forma perezosa
únicamente al instanciar el dispositivo físico virtual.
"""

from __future__ import annotations

import ctypes
import gc
from ctypes import Structure, c_short, c_ubyte, c_ushort
from dataclasses import dataclass
from enum import IntEnum, IntFlag
from typing import Any, Callable

# Guía accionable cuando el bus virtual de kernel no está disponible.
VIGEM_FIX_GUIDE = (
    "ViGEmBus no está activo en Windows (VIGEM_ERROR_BUS_NOT_FOUND).\n"
    "Aunque los archivos de ViGEmBus 1.17.333.0 están instalados en el sistema,\n"
    "el dispositivo virtual 'Nefarius\\ViGEmBus\\Gen1' no está cargado.\n"
    "Para repararlo, abre PowerShell como Administrador y ejecuta:\n"
    "  winget upgrade --id ViGEm.ViGEmBus\n"
    "o bien reinstala el nodo del bus con devcon:\n"
    '  & "C:\\Program Files\\Nefarius Software Solutions\\Virtual Gamepad Emulation Bus Driver\\devcon.exe" '
    'install "C:\\Program Files\\Nefarius Software Solutions\\Virtual Gamepad Emulation Bus Driver\\ViGEmBus.inf" '
    "Nefarius\\ViGEmBus\\Gen1\n"
    "(También puedes probar sin el driver usando --dry-run / --simulate)."
)


class ViGEmBusUnavailableError(RuntimeError):
    """Se lanza cuando no es posible conectarse al driver kernel ViGEmBus."""


class GamepadProfile(IntEnum):
    """Perfiles de control soportados por el protocolo (offset 2)."""

    XBOX360 = 0
    DS4 = 1


class ButtonMask(IntFlag):
    """Máscara de 16 bits canónica definida en `protocol/spec.md`."""

    BTN_SOUTH = 0x0001  # Xbox A / DS4 Cross
    BTN_EAST = 0x0002  # Xbox B / DS4 Circle
    BTN_WEST = 0x0004  # Xbox X / DS4 Square
    BTN_NORTH = 0x0008  # Xbox Y / DS4 Triangle
    BTN_LB = 0x0010  # Xbox LB / DS4 L1
    BTN_RB = 0x0020  # Xbox RB / DS4 R1
    BTN_BACK = 0x0040  # Xbox Back / DS4 Share
    BTN_START = 0x0080  # Xbox Start / DS4 Options
    BTN_L3 = 0x0100  # Xbox Left Thumb / DS4 L3
    BTN_R3 = 0x0200  # Xbox Right Thumb / DS4 R3
    BTN_GUIDE = 0x0400  # Xbox Guide / DS4 PS
    DPAD_UP = 0x0800
    DPAD_DOWN = 0x1000
    DPAD_LEFT = 0x2000
    DPAD_RIGHT = 0x4000
    BTN_EXTRA = 0x8000  # Xbox reservado / DS4 Touchpad click


@dataclass(frozen=True, slots=True)
class GamepadState:
    """Estado decodificado del mando a partir del paquete de 16 bytes."""

    profile: GamepadProfile = GamepadProfile.XBOX360
    buttons: int = 0
    lx: int = 0
    ly: int = 0
    rx: int = 0
    ry: int = 0
    lt: int = 0
    rt: int = 0
    seq: int = 0

    @classmethod
    def neutral(cls, profile: GamepadProfile = GamepadProfile.XBOX360) -> GamepadState:
        """Retorna un estado completamente en reposo."""
        return cls(profile=profile)


class XUSB_BUTTON(IntFlag):
    """Constantes ABI de XUSB/XInput (idénticas a `vgamepad.api.XUSB_BUTTON`)."""

    XUSB_GAMEPAD_DPAD_UP = 0x0001
    XUSB_GAMEPAD_DPAD_DOWN = 0x0002
    XUSB_GAMEPAD_DPAD_LEFT = 0x0004
    XUSB_GAMEPAD_DPAD_RIGHT = 0x0008
    XUSB_GAMEPAD_START = 0x0010
    XUSB_GAMEPAD_BACK = 0x0020
    XUSB_GAMEPAD_LEFT_THUMB = 0x0040
    XUSB_GAMEPAD_RIGHT_THUMB = 0x0080
    XUSB_GAMEPAD_LEFT_SHOULDER = 0x0100
    XUSB_GAMEPAD_RIGHT_SHOULDER = 0x0200
    XUSB_GAMEPAD_GUIDE = 0x0400
    XUSB_GAMEPAD_A = 0x1000
    XUSB_GAMEPAD_B = 0x2000
    XUSB_GAMEPAD_X = 0x4000
    XUSB_GAMEPAD_Y = 0x8000


class DS4_BUTTONS(IntFlag):
    """Constantes ABI de DualShock 4 (idénticas a `vgamepad.api.DS4_BUTTONS`)."""

    DS4_BUTTON_THUMB_RIGHT = 1 << 15
    DS4_BUTTON_THUMB_LEFT = 1 << 14
    DS4_BUTTON_OPTIONS = 1 << 13
    DS4_BUTTON_SHARE = 1 << 12
    DS4_BUTTON_TRIGGER_RIGHT = 1 << 11
    DS4_BUTTON_TRIGGER_LEFT = 1 << 10
    DS4_BUTTON_SHOULDER_RIGHT = 1 << 9
    DS4_BUTTON_SHOULDER_LEFT = 1 << 8
    DS4_BUTTON_TRIANGLE = 1 << 7
    DS4_BUTTON_CIRCLE = 1 << 6
    DS4_BUTTON_CROSS = 1 << 5
    DS4_BUTTON_SQUARE = 1 << 4


class DS4_SPECIAL_BUTTONS(IntFlag):
    """Botones especiales de DS4 (idénticos a `vgamepad.api.DS4_SPECIAL_BUTTONS`)."""

    DS4_SPECIAL_BUTTON_PS = 1 << 0
    DS4_SPECIAL_BUTTON_TOUCHPAD = 1 << 1


class DS4_DPAD_DIRECTIONS(IntEnum):
    """Direcciones HAT del D-Pad de DS4 (idénticas a `vgamepad.api.DS4_DPAD_DIRECTIONS`)."""

    DS4_BUTTON_DPAD_NONE = 0x8
    DS4_BUTTON_DPAD_NORTHWEST = 0x7
    DS4_BUTTON_DPAD_WEST = 0x6
    DS4_BUTTON_DPAD_SOUTHWEST = 0x5
    DS4_BUTTON_DPAD_SOUTH = 0x4
    DS4_BUTTON_DPAD_SOUTHEAST = 0x3
    DS4_BUTTON_DPAD_EAST = 0x2
    DS4_BUTTON_DPAD_NORTHEAST = 0x1
    DS4_BUTTON_DPAD_NORTH = 0x0


class XUSB_REPORT(Structure):
    """Estructura XINPUT_GAMEPAD equivalente a `vgamepad.api.XUSB_REPORT`."""

    _fields_ = [
        ("wButtons", c_ushort),
        ("bLeftTrigger", c_ubyte),
        ("bRightTrigger", c_ubyte),
        ("sThumbLX", c_short),
        ("sThumbLY", c_short),
        ("sThumbRX", c_short),
        ("sThumbRY", c_short),
    ]


class DS4_REPORT(Structure):
    """Estructura HID DS4 equivalente a `vgamepad.api.DS4_REPORT`."""

    _fields_ = [
        ("bThumbLX", c_ubyte),
        ("bThumbLY", c_ubyte),
        ("bThumbRX", c_ubyte),
        ("bThumbRY", c_ubyte),
        ("wButtons", c_ushort),
        ("bSpecial", c_ubyte),
        ("bTriggerL", c_ubyte),
        ("bTriggerR", c_ubyte),
    ]


# Mapeos directos 1:1 para Xbox 360 (sin D-Pad, tratado aparte para anular opuestos)
_XBOX_BUTTON_MAP: tuple[tuple[ButtonMask, XUSB_BUTTON], ...] = (
    (ButtonMask.BTN_SOUTH, XUSB_BUTTON.XUSB_GAMEPAD_A),
    (ButtonMask.BTN_EAST, XUSB_BUTTON.XUSB_GAMEPAD_B),
    (ButtonMask.BTN_WEST, XUSB_BUTTON.XUSB_GAMEPAD_X),
    (ButtonMask.BTN_NORTH, XUSB_BUTTON.XUSB_GAMEPAD_Y),
    (ButtonMask.BTN_LB, XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER),
    (ButtonMask.BTN_RB, XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER),
    (ButtonMask.BTN_BACK, XUSB_BUTTON.XUSB_GAMEPAD_BACK),
    (ButtonMask.BTN_START, XUSB_BUTTON.XUSB_GAMEPAD_START),
    (ButtonMask.BTN_L3, XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB),
    (ButtonMask.BTN_R3, XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB),
    (ButtonMask.BTN_GUIDE, XUSB_BUTTON.XUSB_GAMEPAD_GUIDE),
)

# Mapeos directos 1:1 para DualShock 4 (digitales estándar)
_DS4_BUTTON_MAP: tuple[tuple[ButtonMask, DS4_BUTTONS], ...] = (
    (ButtonMask.BTN_SOUTH, DS4_BUTTONS.DS4_BUTTON_CROSS),
    (ButtonMask.BTN_EAST, DS4_BUTTONS.DS4_BUTTON_CIRCLE),
    (ButtonMask.BTN_WEST, DS4_BUTTONS.DS4_BUTTON_SQUARE),
    (ButtonMask.BTN_NORTH, DS4_BUTTONS.DS4_BUTTON_TRIANGLE),
    (ButtonMask.BTN_LB, DS4_BUTTONS.DS4_BUTTON_SHOULDER_LEFT),
    (ButtonMask.BTN_RB, DS4_BUTTONS.DS4_BUTTON_SHOULDER_RIGHT),
    (ButtonMask.BTN_BACK, DS4_BUTTONS.DS4_BUTTON_SHARE),
    (ButtonMask.BTN_START, DS4_BUTTONS.DS4_BUTTON_OPTIONS),
    (ButtonMask.BTN_L3, DS4_BUTTONS.DS4_BUTTON_THUMB_LEFT),
    (ButtonMask.BTN_R3, DS4_BUTTONS.DS4_BUTTON_THUMB_RIGHT),
)

# Botones especiales de DualShock 4
_DS4_SPECIAL_MAP: tuple[tuple[ButtonMask, DS4_SPECIAL_BUTTONS], ...] = (
    (ButtonMask.BTN_GUIDE, DS4_SPECIAL_BUTTONS.DS4_SPECIAL_BUTTON_PS),
    (ButtonMask.BTN_EXTRA, DS4_SPECIAL_BUTTONS.DS4_SPECIAL_BUTTON_TOUCHPAD),
)

# Resolución de D-Pad (vertical, horizontal) -> dirección DS4 HAT
_DS4_DPAD_MAP: dict[tuple[int, int], DS4_DPAD_DIRECTIONS] = {
    (0, 0): DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_NONE,
    (1, 0): DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_NORTH,
    (1, 1): DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_NORTHEAST,
    (0, 1): DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_EAST,
    (-1, 1): DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_SOUTHEAST,
    (-1, 0): DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_SOUTH,
    (-1, -1): DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_SOUTHWEST,
    (0, -1): DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_WEST,
    (1, -1): DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_NORTHWEST,
}


def clamp_int(value: int, low: int, high: int) -> int:
    if value < low:
        return low
    if value > high:
        return high
    return value


def int16_to_ds4_x(value: int) -> int:
    """Convierte eje X int16 (-32768 izq .. 32767 der) a DS4 uint8 (0..255, 128 centro)."""
    v = clamp_int(value, -32768, 32767)
    if v == 0:
        return 128
    if v > 0:
        return clamp_int(128 + round((v / 32767) * 127), 0, 255)
    return clamp_int(128 - round((-v / 32768) * 128), 0, 255)


def int16_to_ds4_y(value: int) -> int:
    """Convierte eje Y int16 (-32768 abajo .. 32767 arriba) a DS4 uint8 (0 arriba .. 255 abajo, 128 centro)."""
    v = clamp_int(value, -32768, 32767)
    if v == 0:
        return 128
    if v > 0:
        return clamp_int(128 - round((v / 32767) * 128), 0, 255)
    return clamp_int(128 + round((-v / 32768) * 127), 0, 255)


def _resolve_dpad_axes(buttons: int) -> tuple[int, int]:
    """Devuelve (vertical, horizontal) en {-1, 0, 1}, anulando direcciones opuestas."""
    up = bool(buttons & ButtonMask.DPAD_UP)
    down = bool(buttons & ButtonMask.DPAD_DOWN)
    left = bool(buttons & ButtonMask.DPAD_LEFT)
    right = bool(buttons & ButtonMask.DPAD_RIGHT)
    vertical = (1 if up else 0) - (1 if down else 0)
    horizontal = (1 if right else 0) - (1 if left else 0)
    return vertical, horizontal


class SimulatedVX360Gamepad:
    """Mando Xbox 360 en memoria compatible con `vgamepad.VX360Gamepad` (tests / dry-run)."""

    def __init__(self) -> None:
        self.update_count = 0
        self.last_sent_report: XUSB_REPORT | None = None
        self.report = XUSB_REPORT()
        self.callback: Callable[..., Any] | None = None
        self.reset()
        self.update()

    def reset(self) -> None:
        self.report = XUSB_REPORT(
            wButtons=0,
            bLeftTrigger=0,
            bRightTrigger=0,
            sThumbLX=0,
            sThumbLY=0,
            sThumbRX=0,
            sThumbRY=0,
        )

    def press_button(self, button: int) -> None:
        self.report.wButtons = self.report.wButtons | int(button)

    def release_button(self, button: int) -> None:
        self.report.wButtons = self.report.wButtons & ~int(button)

    def left_trigger(self, value: int) -> None:
        self.report.bLeftTrigger = value

    def right_trigger(self, value: int) -> None:
        self.report.bRightTrigger = value

    def left_joystick(self, x_value: int, y_value: int) -> None:
        self.report.sThumbLX = x_value
        self.report.sThumbLY = y_value

    def right_joystick(self, x_value: int, y_value: int) -> None:
        self.report.sThumbRX = x_value
        self.report.sThumbRY = y_value

    def update(self) -> None:
        copied = XUSB_REPORT()
        ctypes.memmove(ctypes.byref(copied), ctypes.byref(self.report), ctypes.sizeof(self.report))
        self.last_sent_report = copied
        self.update_count += 1

    def register_notification(self, callback_function: Callable[..., Any]) -> None:
        self.callback = callback_function

    def unregister_notification(self) -> None:
        self.callback = None


class SimulatedVDS4Gamepad:
    """Mando DualShock 4 en memoria compatible con `vgamepad.VDS4Gamepad` (tests / dry-run)."""

    def __init__(self) -> None:
        self.update_count = 0
        self.last_sent_report: DS4_REPORT | None = None
        self.report = DS4_REPORT()
        self.callback: Callable[..., Any] | None = None
        self.reset()
        self.update()

    def reset(self) -> None:
        self.report = DS4_REPORT(
            bThumbLX=128,
            bThumbLY=128,
            bThumbRX=128,
            bThumbRY=128,
            wButtons=int(DS4_DPAD_DIRECTIONS.DS4_BUTTON_DPAD_NONE),
            bSpecial=0,
            bTriggerL=0,
            bTriggerR=0,
        )

    def press_button(self, button: int) -> None:
        self.report.wButtons = self.report.wButtons | int(button)

    def release_button(self, button: int) -> None:
        self.report.wButtons = self.report.wButtons & ~int(button)

    def press_special_button(self, special_button: int) -> None:
        self.report.bSpecial = self.report.bSpecial | int(special_button)

    def release_special_button(self, special_button: int) -> None:
        self.report.bSpecial = self.report.bSpecial & ~int(special_button)

    def directional_pad(self, direction: int) -> None:
        self.report.wButtons = (self.report.wButtons & ~0x0F) | (int(direction) & 0x0F)

    def left_trigger(self, value: int) -> None:
        self.report.bTriggerL = value

    def right_trigger(self, value: int) -> None:
        self.report.bTriggerR = value

    def left_joystick(self, x_value: int, y_value: int) -> None:
        self.report.bThumbLX = x_value
        self.report.bThumbLY = y_value

    def right_joystick(self, x_value: int, y_value: int) -> None:
        self.report.bThumbRX = x_value
        self.report.bThumbRY = y_value

    def update(self) -> None:
        copied = DS4_REPORT()
        ctypes.memmove(ctypes.byref(copied), ctypes.byref(self.report), ctypes.sizeof(self.report))
        self.last_sent_report = copied
        self.update_count += 1

    def register_notification(self, callback_function: Callable[..., Any]) -> None:
        self.callback = callback_function

    def unregister_notification(self) -> None:
        self.callback = None


def _import_vgamepad_windows() -> Any:
    """Importa `vgamepad` de forma perezosa traduciendo errores de bus a un mensaje claro."""
    try:
        import vgamepad as vg

        return vg
    except RuntimeError as exc:
        msg = str(exc)
        if "VIGEM_ERROR_BUS" in msg:
            raise ViGEmBusUnavailableError(f"{msg}\n\n{VIGEM_FIX_GUIDE}") from exc
        raise


def _default_xbox_factory() -> Any:
    vg = _import_vgamepad_windows()
    try:
        return vg.VX360Gamepad()
    except RuntimeError as exc:
        if "VIGEM_ERROR_BUS" in str(exc):
            raise ViGEmBusUnavailableError(f"{exc}\n\n{VIGEM_FIX_GUIDE}") from exc
        raise


def _default_ds4_factory() -> Any:
    vg = _import_vgamepad_windows()
    try:
        return vg.VDS4Gamepad()
    except RuntimeError as exc:
        if "VIGEM_ERROR_BUS" in str(exc):
            raise ViGEmBusUnavailableError(f"{exc}\n\n{VIGEM_FIX_GUIDE}") from exc
        raise


class VirtualGamepadDriver:
    """Controlador de mando virtual con soporte para cambio de perfil en caliente."""

    def __init__(
        self,
        initial_profile: GamepadProfile = GamepadProfile.XBOX360,
        xbox_factory: Callable[[], Any] | None = None,
        ds4_factory: Callable[[], Any] | None = None,
        simulate: bool = False,
    ) -> None:
        self.simulate = simulate
        if simulate:
            self._xbox_factory = xbox_factory or SimulatedVX360Gamepad
            self._ds4_factory = ds4_factory or SimulatedVDS4Gamepad
        else:
            self._xbox_factory = xbox_factory or _default_xbox_factory
            self._ds4_factory = ds4_factory or _default_ds4_factory

        self._profile = GamepadProfile(initial_profile)
        self._device: Any = self._create_device(self._profile)
        self.reset_count = 0

    @property
    def profile(self) -> GamepadProfile:
        return self._profile

    @property
    def device(self) -> Any:
        return self._device

    def _create_device(self, profile: GamepadProfile) -> Any:
        if profile == GamepadProfile.XBOX360:
            return self._xbox_factory()
        if profile == GamepadProfile.DS4:
            return self._ds4_factory()
        raise ValueError(f"Perfil no soportado: {profile!r}")

    def set_profile(self, profile: GamepadProfile) -> None:
        """Alterna entre Xbox 360 y DualShock 4 liberando el dispositivo previo."""
        target_profile = GamepadProfile(profile)
        if self._device is not None and target_profile == self._profile:
            return

        if self._device is not None:
            self._device.reset()
            self._device.update()
            old_device = self._device
            self._device = None
            del old_device
            gc.collect()

        self._profile = target_profile
        self._device = self._create_device(target_profile)

    def apply_state(self, state: GamepadState) -> None:
        """Aplica el estado completo del mando en un único `update()`."""
        if self._device is None:
            raise RuntimeError("El controlador virtual ya fue cerrado.")

        if state.profile != self._profile:
            self.set_profile(state.profile)

        buttons = state.buttons & 0xFFFF
        lt = clamp_int(state.lt, 0, 255)
        rt = clamp_int(state.rt, 0, 255)
        lx = clamp_int(state.lx, -32768, 32767)
        ly = clamp_int(state.ly, -32768, 32767)
        rx = clamp_int(state.rx, -32768, 32767)
        ry = clamp_int(state.ry, -32768, 32767)

        dev = self._device
        dev.reset()

        dpad_v, dpad_h = _resolve_dpad_axes(buttons)

        if self._profile == GamepadProfile.XBOX360:
            for mask, xusb_btn in _XBOX_BUTTON_MAP:
                if buttons & mask:
                    dev.press_button(button=xusb_btn)
            if dpad_v == 1:
                dev.press_button(button=XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP)
            elif dpad_v == -1:
                dev.press_button(button=XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN)
            if dpad_h == 1:
                dev.press_button(button=XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT)
            elif dpad_h == -1:
                dev.press_button(button=XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT)

            dev.left_joystick(x_value=lx, y_value=ly)
            dev.right_joystick(x_value=rx, y_value=ry)
        else:
            for mask, ds4_btn in _DS4_BUTTON_MAP:
                if buttons & mask:
                    dev.press_button(button=ds4_btn)
            for mask, ds4_special in _DS4_SPECIAL_MAP:
                if buttons & mask:
                    dev.press_special_button(special_button=ds4_special)
            dev.directional_pad(direction=_DS4_DPAD_MAP[(dpad_v, dpad_h)])

            dev.left_joystick(x_value=int16_to_ds4_x(lx), y_value=int16_to_ds4_y(ly))
            dev.right_joystick(x_value=int16_to_ds4_x(rx), y_value=int16_to_ds4_y(ry))

        dev.left_trigger(value=lt)
        dev.right_trigger(value=rt)
        dev.update()

    def reset(self) -> None:
        """Resetea inmediatamente todos los botones y ejes a su estado neutro."""
        if self._device is None:
            return
        self._device.reset()
        self._device.update()
        self.reset_count += 1

    def close(self) -> None:
        """Libera el dispositivo virtual tras dejarlo en reposo."""
        if self._device is None:
            return
        try:
            self._device.reset()
            self._device.update()
        finally:
            old_device = self._device
            self._device = None
            del old_device
            gc.collect()
