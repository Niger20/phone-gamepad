"""Watchdog de seguridad (Failsafe) para liberar el mando tras inactividad."""

from __future__ import annotations

import asyncio
import time
from typing import Callable


class InputFailsafe:
    """Dispara `on_timeout()` si pasan más de `timeout_s` segundos sin paquetes válidos."""

    def __init__(
        self,
        on_timeout: Callable[[], None],
        timeout_s: float = 0.4,
        check_interval_s: float = 0.02,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if timeout_s <= 0:
            raise ValueError("timeout_s debe ser mayor que 0.")
        if check_interval_s <= 0:
            raise ValueError("check_interval_s debe ser mayor que 0.")

        self._on_timeout = on_timeout
        self.timeout_s = timeout_s
        self.check_interval_s = check_interval_s
        self._clock = clock

        self._last_packet_ts: float | None = None
        self._active = False
        self._task: asyncio.Task[None] | None = None
        self.timeout_count = 0

    @property
    def is_active(self) -> bool:
        """Indica si hay entrada activa siendo vigilada por el watchdog."""
        return self._active

    def touch(self) -> None:
        """Registra la recepción de un paquete válido y en orden."""
        self._last_packet_ts = self._clock()
        self._active = True

    def check_now(self) -> bool:
        """Evalúa el timeout de forma síncrona. Retorna `True` si disparó reset."""
        if not self._active or self._last_packet_ts is None:
            return False

        if (self._clock() - self._last_packet_ts) > self.timeout_s:
            self._active = False
            self._last_packet_ts = None
            self.timeout_count += 1
            self._on_timeout()
            return True

        return False

    async def _run(self) -> None:
        try:
            while True:
                await asyncio.sleep(self.check_interval_s)
                self.check_now()
        except asyncio.CancelledError:
            return

    def start(self) -> None:
        """Inicia la tarea de vigilancia en el event loop actual."""
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._run(), name="input-failsafe")

    async def stop(self) -> None:
        """Detiene la tarea de vigilancia limpiamente."""
        if self._task is None:
            return
        task = self._task
        self._task = None
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
