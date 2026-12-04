"""Pan sweep at multiple tilt angles when no target is visible."""

from __future__ import annotations

import logging

from hardware.config import PAN_MAX, PAN_MIN

logger = logging.getLogger(__name__)


def parse_tilt_angles(
    raw: str,
    *,
    levels: int,
    tilt_min: float,
    tilt_max: float,
) -> list[float]:
    """Comma-separated degrees, or `levels` evenly spaced between tilt limits."""
    text = raw.strip()
    if text:
        angles = [float(part.strip()) for part in text.split(",") if part.strip()]
        return [max(tilt_min, min(tilt_max, a)) for a in angles]

    count = max(1, levels)
    if count == 1:
        return [(tilt_min + tilt_max) / 2]
    span = tilt_max - tilt_min
    return [tilt_min + span * i / (count - 1) for i in range(count)]


def build_search_waypoints(
    tilt_angles: list[float],
    pan_steps: int,
    *,
    pan_min: float = PAN_MIN,
    pan_max: float = PAN_MAX,
) -> list[tuple[float, float]]:
    """For each tilt, step pan from min to max (inclusive)."""
    steps = max(1, pan_steps)
    waypoints: list[tuple[float, float]] = []
    for tilt in tilt_angles:
        if steps == 1:
            pans = [(pan_min + pan_max) / 2]
        else:
            span = pan_max - pan_min
            pans = [pan_min + span * i / (steps - 1) for i in range(steps)]
        for pan in pans:
            waypoints.append((pan, tilt))
    return waypoints


def slew_toward(
    pan: float,
    tilt: float,
    target_pan: float,
    target_tilt: float,
    max_step_deg: float,
) -> tuple[float, float]:
    """Move pan/tilt toward target by at most max_step_deg per axis per update."""

    def _axis(cur: float, tgt: float) -> float:
        delta = tgt - cur
        step = max(0.0, max_step_deg)
        if abs(delta) <= step:
            return tgt
        return cur + step if delta > 0 else cur - step

    return _axis(pan, target_pan), _axis(tilt, target_tilt)


class PanTiltSearch:
    """Slew through pan/tilt waypoints; advance after dwelling at each pose."""

    def __init__(
        self,
        waypoints: list[tuple[float, float]],
        *,
        dwell_s: float,
    ) -> None:
        self._waypoints = waypoints
        self._dwell_s = max(0.0, dwell_s)
        self._index = 0
        self._arrived_at: float | None = None

    @property
    def waypoint_count(self) -> int:
        return len(self._waypoints)

    def reset(self) -> None:
        self._index = 0
        self._arrived_at = None

    def target(self) -> tuple[float, float]:
        if not self._waypoints:
            return 0.0, 0.0
        return self._waypoints[self._index]

    def notify_after_motion(
        self,
        now: float,
        pan: float,
        tilt: float,
        *,
        arrive_deg: float,
    ) -> None:
        if not self._waypoints:
            return

        tgt_pan, tgt_tilt = self.target()
        tol = max(0.5, arrive_deg)
        if abs(pan - tgt_pan) > tol or abs(tilt - tgt_tilt) > tol:
            self._arrived_at = None
            return

        if self._arrived_at is None:
            self._arrived_at = now
            logger.debug("search arrived pan=%.0f tilt=%.0f", pan, tilt)
            return

        if now - self._arrived_at < self._dwell_s:
            return

        self._index = (self._index + 1) % len(self._waypoints)
        self._arrived_at = None
        n_pan, n_tilt = self.target()
        logger.info(
            "search waypoint %d/%d → pan=%.0f° tilt=%.0f°",
            self._index + 1,
            len(self._waypoints),
            n_pan,
            n_tilt,
        )