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


class PanTiltSearch:
    """Advance one (pan, tilt) pose every interval while idle."""

    def __init__(self, waypoints: list[tuple[float, float]], interval_s: float) -> None:
        self._waypoints = waypoints
        self._interval_s = max(0.05, interval_s)
        self._index = 0
        self._last_step_time: float | None = None

    @property
    def waypoint_count(self) -> int:
        return len(self._waypoints)

    def reset(self) -> None:
        self._index = 0
        self._last_step_time = None

    def maybe_step(self, now: float) -> tuple[float, float] | None:
        if not self._waypoints:
            return None

        if self._last_step_time is None:
            self._last_step_time = now
            pan, tilt = self._waypoints[0]
            logger.debug("search start pan=%.0f tilt=%.0f", pan, tilt)
            return pan, tilt

        elapsed = now - self._last_step_time
        if elapsed < self._interval_s:
            return None

        self._index = (self._index + 1) % len(self._waypoints)
        self._last_step_time = now
        pan, tilt = self._waypoints[self._index]
        logger.info(
            "search step %d/%d pan=%.0f° tilt=%.0f°",
            self._index + 1,
            len(self._waypoints),
            pan,
            tilt,
        )
        return pan, tilt