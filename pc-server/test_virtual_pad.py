"""Script de diagnóstico para verificar el mando virtual (Fase 1).

Mueve ambos joysticks en círculo, modula los gatillos LT/RT y pulsa
secuencialmente los botones A/B/X/Y (Cruz/Círculo/Cuadrado/Triángulo).

Ejemplo de uso en Windows (con `joy.cpl` abierto):
    pc-server\\.venv\\Scripts\\python.exe pc-server\\test_virtual_pad.py --profile xbox --duration 6
    pc-server\\.venv\\Scripts\\python.exe pc-server\\test_virtual_pad.py --profile both --dry-run
"""

from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path

# Permitir ejecución directa desde la raíz del workspace
SERVER_DIR = Path(__file__).resolve().parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from gamepad_driver import (  # noqa: E402
    ButtonMask,
    GamepadProfile,
    GamepadState,
    ViGEmBusUnavailableError,
    VirtualGamepadDriver,
)

FACE_BUTTONS: tuple[tuple[str, ButtonMask], ...] = (
    ("A / Cross", ButtonMask.BTN_SOUTH),
    ("B / Circle", ButtonMask.BTN_EAST),
    ("X / Square", ButtonMask.BTN_WEST),
    ("Y / Triangle", ButtonMask.BTN_NORTH),
)


def run_profile_test(
    driver: VirtualGamepadDriver,
    profile: GamepadProfile,
    duration_s: float,
    hz: float = 60.0,
) -> int:
    """Ejecuta el patrón de prueba circular y de botones para un perfil."""
    driver.set_profile(profile)
    print(f"\n[TEST] Perfil activo: {profile.name} ({duration_s:.1f}s @ {hz:.0f} Hz)")
    if not driver.simulate:
        print("       Abre 'joy.cpl' en Windows para observar el movimiento en tiempo real.")

    period = 1.0 / hz
    start = time.monotonic()
    frames = 0
    last_btn_label = ""
    seq = 0

    while True:
        elapsed = time.monotonic() - start
        if elapsed >= duration_s:
            break

        angle = elapsed * 2.0 * math.pi  # 1 vuelta por segundo
        lx = int(32767 * math.cos(angle))
        ly = int(32767 * math.sin(angle))
        rx = int(32767 * math.cos(-angle))
        ry = int(32767 * math.sin(-angle))

        trigger_wave = (math.sin(angle) + 1.0) * 0.5
        lt = round(trigger_wave * 255)
        rt = round((1.0 - trigger_wave) * 255)

        btn_idx = int(elapsed / 0.5) % len(FACE_BUTTONS)
        btn_label, btn_mask = FACE_BUTTONS[btn_idx]
        if btn_label != last_btn_label:
            print(f"  t={elapsed:4.2f}s | Pulsando: {btn_label:<12} | L=({lx:6d}, {ly:6d}) | LT={lt:3d} RT={rt:3d}")
            last_btn_label = btn_label

        driver.apply_state(
            GamepadState(
                profile=profile,
                buttons=int(btn_mask),
                lx=lx,
                ly=ly,
                rx=rx,
                ry=ry,
                lt=lt,
                rt=rt,
                seq=seq,
            )
        )
        seq = (seq + 1) & 0xFF
        frames += 1

        next_tick = start + frames * period
        sleep_s = next_tick - time.monotonic()
        if sleep_s > 0:
            time.sleep(sleep_s)

    driver.reset()
    print(f"[OK] {profile.name}: {frames} reportes enviados, mando reseteado a neutro.")
    return frames


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prueba de diagnóstico del mando virtual (Fase 1).")
    parser.add_argument(
        "--duration",
        type=float,
        default=4.0,
        help="Duración en segundos por cada perfil probado (por defecto: 4.0).",
    )
    parser.add_argument(
        "--profile",
        choices=("xbox", "ds4", "both"),
        default="xbox",
        help="Perfil a probar: xbox, ds4 o both (por defecto: xbox).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Ejecuta en modo simulado en memoria sobre vgamepad.api sin requerir ViGEmBus.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.duration <= 0:
        print("[ERROR] --duration debe ser mayor que 0.", file=sys.stderr)
        return 1

    if args.profile == "xbox":
        profiles = [GamepadProfile.XBOX360]
    elif args.profile == "ds4":
        profiles = [GamepadProfile.DS4]
    else:
        profiles = [GamepadProfile.XBOX360, GamepadProfile.DS4]

    mode_label = "SIMULADO (--dry-run)" if args.dry_run else "HARDWARE VIRTUAL (ViGEmBus)"
    print(f"=== Diagnóstico de Mando Virtual [{mode_label}] ===")

    driver: VirtualGamepadDriver | None = None
    try:
        driver = VirtualGamepadDriver(initial_profile=profiles[0], simulate=args.dry_run)
        if not args.dry_run:
            time.sleep(0.3)  # Breve margen para que Windows enumere el mando
        for profile in profiles:
            run_profile_test(driver, profile, duration_s=args.duration)
        return 0
    except ViGEmBusUnavailableError as exc:
        print(f"\n[ERROR] {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n[INFO] Prueba interrumpida por el usuario.")
        return 130
    finally:
        if driver is not None:
            driver.close()


if __name__ == "__main__":
    raise SystemExit(main())
