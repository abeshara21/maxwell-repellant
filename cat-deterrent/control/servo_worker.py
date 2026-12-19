"""Fixed-rate servo / control loop decoupled from camera capture."""

from __future__ import annotations

import logging
import threading
import time
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from control.closed_loop import ClosedLoopTracker

logger = logging.getLogger(__name__)


class ServoControlWorker:
    """Runs ClosedLoopTracker.tick() at a steady rate (default 50 Hz)."""

    def __init__(
        self,
        tracker: ClosedLoopTracker,
        *,
        hz: float = 50.0,
        on_tick: Callable[[float], None] | None = None,
    ) -> None:
        self._tracker = tracker
        self._hz = max(1.0, hz)
        self._period = 1.0 / self._hz
        self._on_tick = on_tick
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run,
            name="servo-control",
            daemon=True,
        )
        self._thread.start()
        logger.info("servo control thread %.1f Hz", self._hz)

    def _run(self) -> None:
        while not self._stop.is_set():
            t0 = time.monotonic()
            self._tracker.tick(now=t0)
            if self._on_tick is not None:
                try:
                    self._on_tick(t0)
                except Exception:
                    logger.exception("servo on_tick failed")
            elapsed = time.monotonic() - t0
            sleep_s = self._period - elapsed
            if sleep_s > 0:
                self._stop.wait(timeout=sleep_s)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None