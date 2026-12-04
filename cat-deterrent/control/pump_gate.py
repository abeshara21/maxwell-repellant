"""Auto pump bursts when the cat is centered (non-blocking)."""

from __future__ import annotations

import logging

from hardware.config import PUMP_BURST_DURATION
from hardware.pump_controller import PumpController

logger = logging.getLogger(__name__)


class AutoPumpGate:
    """
    Fire the pump when tracking is locked on target, with cooldown and dwell.

    Does not block the control loop; call ``tick()`` every frame.
    """

    def __init__(
        self,
        pump: PumpController,
        *,
        enabled: bool,
        burst_s: float = PUMP_BURST_DURATION,
        cooldown_s: float,
        min_confidence: float,
        require_trusted: bool,
        on_target_hold_s: float,
        dry_run: bool = False,
    ) -> None:
        self._pump = pump
        self._enabled = enabled
        self._burst_s = max(0.05, burst_s)
        self._cooldown_s = max(0.0, cooldown_s)
        self._min_conf = min_confidence
        self._require_trusted = require_trusted
        self._hold_s = max(0.0, on_target_hold_s)
        self._dry_run = dry_run
        self._burst_off_at: float | None = None
        self._last_burst_at = -1e9
        self._on_target_since: float | None = None
        self._splashing = False

    @property
    def splashing(self) -> bool:
        return self._splashing

    def close(self) -> None:
        self._finish_burst()
        self._pump.close()

    def _finish_burst(self) -> None:
        if self._burst_off_at is not None or self._pump.is_on:
            if not self._dry_run:
                self._pump.off()
            else:
                logger.info("pump dry-run OFF")
        self._burst_off_at = None
        self._splashing = False

    def _start_burst(self, now: float) -> None:
        self._last_burst_at = now
        self._burst_off_at = now + self._burst_s
        self._splashing = True
        if self._dry_run:
            logger.info("pump dry-run burst %.2fs", self._burst_s)
            return
        self._pump.on()
        logger.info("pump ON burst %.2fs", self._burst_s)

    def tick(
        self,
        now: float,
        *,
        on_target: bool,
        has_cat: bool,
        searching: bool,
        trusted: bool,
        confidence: float,
    ) -> None:
        if self._burst_off_at is not None and now >= self._burst_off_at:
            self._finish_burst()

        if not self._enabled:
            self._on_target_since = None
            return

        if not on_target or not has_cat or searching:
            self._on_target_since = None
            return

        if self._require_trusted and not trusted:
            self._on_target_since = None
            return

        if confidence < self._min_conf:
            self._on_target_since = None
            return

        if self._on_target_since is None:
            self._on_target_since = now

        if now - self._on_target_since < self._hold_s:
            return

        if self._burst_off_at is not None or self._pump.is_on:
            return

        if now - self._last_burst_at < self._cooldown_s:
            return

        self._start_burst(now)