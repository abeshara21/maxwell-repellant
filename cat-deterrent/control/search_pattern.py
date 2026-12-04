"""Pan/tilt search patterns when no target is visible."""

from __future__ import annotations

import logging
import math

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


def _pan_positions_from_center(
    pan_min: float,
    pan_max: float,
    pan_steps: int,
) -> list[float]:
    """Pan angles: center, then ±1 step, ±2 steps, … within limits."""
    cx = (pan_min + pan_max) / 2.0
    half = (pan_max - pan_min) / 2.0
    if pan_steps <= 1 or half <= 0:
        return [cx]
    step = half / (pan_steps - 1)
    positions = [cx]
    for ring in range(1, pan_steps):
        for off in (ring * step, -ring * step):
            positions.append(max(pan_min, min(pan_max, cx + off)))
    return positions


def build_spiral_waypoints(
    tilt_angles: list[float],
    pan_steps: int,
    *,
    pan_min: float = PAN_MIN,
    pan_max: float = PAN_MAX,
    tilt_min: float,
    tilt_max: float,
) -> list[tuple[float, float]]:
    """Start at pan/tilt center, then visit poses in expanding spiral order."""
    cx = (pan_min + pan_max) / 2.0
    cy = (tilt_min + tilt_max) / 2.0
    half_p = max((pan_max - pan_min) / 2.0, 1e-6)
    half_t = max((tilt_max - tilt_min) / 2.0, 1e-6)

    pans = _pan_positions_from_center(pan_min, pan_max, pan_steps)
    tilts = {max(tilt_min, min(tilt_max, t)) for t in tilt_angles}
    tilts.add(cy)

    candidates: list[tuple[float, float]] = [(p, t) for t in tilts for p in pans]

    def _spiral_order(pt: tuple[float, float]) -> tuple[float, float]:
        pan, tilt = pt
        radius = math.hypot((pan - cx) / half_p, (tilt - cy) / half_t)
        angle = math.atan2(tilt - cy, pan - cx)
        return (radius, angle)

    candidates.sort(key=_spiral_order)

    waypoints: list[tuple[float, float]] = []
    seen: set[tuple[float, float]] = set()
    for pan, tilt in candidates:
        key = (round(pan, 1), round(tilt, 1))
        if key in seen:
            continue
        seen.add(key)
        waypoints.append((pan, tilt))

    if not waypoints:
        return [(cx, cy)]

    p0, t0 = waypoints[0]
    if abs(p0 - cx) > 0.5 or abs(t0 - cy) > 0.5:
        center_key = (round(cx, 1), round(cy, 1))
        if center_key not in seen:
            waypoints.insert(0, (cx, cy))
        else:
            for idx, (p, t) in enumerate(waypoints):
                if abs(p - cx) < 0.5 and abs(t - cy) < 0.5:
                    if idx != 0:
                        waypoints.insert(0, waypoints.pop(idx))
                    break

    return waypoints


def build_search_waypoints_for_pattern(
    pattern: str,
    tilt_angles: list[float],
    pan_steps: int,
    *,
    pan_min: float = PAN_MIN,
    pan_max: float = PAN_MAX,
    tilt_min: float,
    tilt_max: float,
) -> list[tuple[float, float]]:
    if pattern.strip().lower() == "sweep":
        return build_search_waypoints(
            tilt_angles, pan_steps, pan_min=pan_min, pan_max=pan_max
        )
    return build_spiral_waypoints(
        tilt_angles,
        pan_steps,
        pan_min=pan_min,
        pan_max=pan_max,
        tilt_min=tilt_min,
        tilt_max=tilt_max,
    )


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