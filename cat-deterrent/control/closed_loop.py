"""Closed-loop tracker: detection in frame → pan/tilt servos."""

from __future__ import annotations

import logging
import time

from control.aim_mapper import AimError, error_from_detection, proportional_step
from hardware.servo_controller import ServoController
from vision.types import Detection

logger = logging.getLogger(__name__)


class ClosedLoopTracker:
    """Proportional aim toward image center; no pump in v1."""

    def __init__(self, servos: ServoController, *, dry_run: bool = False) -> None:
        self._servos = servos
        self._dry_run = dry_run
        self._on_target = False
        self._last_error: AimError | None = None
        self._last_target_time: float | None = None

    @property
    def on_target(self) -> bool:
        return self._on_target

    @property
    def last_error(self) -> AimError | None:
        return self._last_error

    def update(
        self,
        detection: Detection | None,
        frame_width: int,
        frame_height: int,
    ) -> None:
        if detection is None:
            self._on_target = False
            self._last_error = None
            return

        self._last_target_time = time.monotonic()
        err = error_from_detection(detection, frame_width, frame_height)
        self._last_error = err

        new_pan, new_tilt, self._on_target = proportional_step(
            err, self._servos.pan, self._servos.tilt
        )

        if self._on_target:
            logger.debug("on target ex=%.3f ey=%.3f", err.ex, err.ey)
            return

        if self._dry_run:
            logger.info(
                "aim dry-run pan %.1f→%.1f tilt %.1f→%.1f ex=%.3f ey=%.3f",
                self._servos.pan,
                new_pan,
                self._servos.tilt,
                new_tilt,
                err.ex,
                err.ey,
            )
            return

        self._servos.set_pan(new_pan)
        self._servos.set_tilt(new_tilt)

    def close(self) -> None:
        self._servos.close()