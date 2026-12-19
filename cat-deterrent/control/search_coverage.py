"""Center-first lawnmower search sized from the camera field of view.

Statistical model
-----------------
The cat's bearing is unknown inside the servo limits. Two facts pick the path:

1. Coverage. A Camera Module 2 sees about 62.2° horizontally and 48.8°
   vertically (Raspberry Pi IMX219 spec). Detections near the edge of the
   frame are weaker, so only ``edge_keep`` of that vertical FOV counts as a
   reliable look. Successive tilt rows are spaced at
   ``vfov * edge_keep * (1 - overlap)`` so every elevation is inside a
   reliable look, with overlap left for a detector that misses on one frame.
   That is the standard boustrophedon (lawnmower) spacing for a sensor with
   a finite footprint.

2. Prior. The rig is aimed at the area that matters, so a cat is more likely
   near the middle of the pan/tilt limits than at a mechanical stop. A
   triangular prior peaks at the midpoint and is zero at the stops. For a
   stationary target, Koopman search spends look-time in proportion to that
   prior: the head moves slower near the pan center and the rows are ordered
   center-out, so the likely band is swept first on every cycle.

Motion is continuous. There is no dwell at the corners.
"""

from __future__ import annotations

import logging

from control.config import SEARCH_KOOPMAN_FLOOR

logger = logging.getLogger(__name__)

# Camera Module 2 (Sony IMX219), Raspberry Pi specification.
CAM_V2_HFOV_DEG = 62.2
CAM_V2_VFOV_DEG = 48.8


def row_pitch_deg(vfov_deg: float, *, edge_keep: float = 0.70, overlap: float = 0.25) -> float:
    """Degrees between tilt rows so reliable looks overlap."""
    useful = max(1.0, vfov_deg) * min(1.0, max(0.2, edge_keep))
    gap = useful * (1.0 - min(0.8, max(0.0, overlap)))
    return max(8.0, gap)


def center_out_tilts(tilt_min: float, tilt_max: float, pitch: float) -> list[float]:
    """Tilt rows covering [tilt_min, tilt_max], closest to center first."""
    if tilt_max < tilt_min:
        tilt_min, tilt_max = tilt_max, tilt_min
    cy = (tilt_min + tilt_max) / 2.0
    if pitch <= 0 or tilt_max - tilt_min < 1.0:
        return [cy]

    levels: list[float] = []
    t = tilt_min
    while t < tilt_max - 0.5:
        levels.append(t)
        t += pitch
    levels.append(tilt_max)

    deduped: list[float] = []
    for value in levels:
        if all(abs(value - kept) > 2.0 for kept in deduped):
            deduped.append(value)
    deduped.sort(key=lambda value: (abs(value - cy), value))
    return deduped or [cy]


def koopman_step_deg(
    pan: float,
    pan_min: float,
    pan_max: float,
    max_step: float,
    *,
    floor: float = 0.45,
) -> float:
    """Smaller steps where the triangular pan prior is higher."""
    half = abs(pan_max - pan_min) / 2.0
    mid = (pan_min + pan_max) / 2.0
    if half <= 1e-6:
        return max(0.4, max_step * floor)
    prior = max(0.0, 1.0 - abs(pan - mid) / half)
    floor = min(1.0, max(0.15, floor))
    scale = floor + (1.0 - floor) * (1.0 - prior)
    return max(0.4, max_step * scale)


def _move(current: float, goal: float, step: float) -> float:
    delta = goal - current
    if abs(delta) <= step:
        return goal
    return current + step if delta > 0 else current - step


class CoverageSearch:
    """Continuous center-first boustrophedon over the servo rectangle."""

    def __init__(
        self,
        *,
        pan_min: float,
        pan_max: float,
        tilt_min: float,
        tilt_max: float,
        vfov_deg: float = CAM_V2_VFOV_DEG,
        hfov_deg: float = CAM_V2_HFOV_DEG,
        overlap: float = 0.25,
        edge_keep: float = 0.70,
    ) -> None:
        if pan_max < pan_min:
            pan_min, pan_max = pan_max, pan_min
        if tilt_max < tilt_min:
            tilt_min, tilt_max = tilt_max, tilt_min
        self.pan_min = pan_min
        self.pan_max = pan_max
        self.hfov_deg = hfov_deg
        self.pitch = row_pitch_deg(vfov_deg, edge_keep=edge_keep, overlap=overlap)
        self.rows = center_out_tilts(tilt_min, tilt_max, self.pitch)
        self._row = 0
        self._direction = 1
        self._seek_entry = False
        self._ready = False

    @property
    def waypoint_count(self) -> int:
        return len(self.rows)

    def reset(self) -> None:
        self._row = 0
        self._direction = 1
        self._seek_entry = False
        self._ready = False

    def describe(self) -> str:
        tilts = ", ".join(f"{t:.0f}" for t in self.rows)
        return (
            f"coverage: {len(self.rows)} tilt rows pitch={self.pitch:.0f}° "
            f"(vfov reliable look, center first) tilts=[{tilts}] "
            f"hfov={self.hfov_deg:.0f}°"
        )

    def next_pose(
        self,
        pan: float,
        tilt: float,
        *,
        max_step: float,
        arrive_deg: float,
    ) -> tuple[float, float]:
        if not self.rows:
            return pan, tilt
        if not self._ready:
            # Reach the nearer pan stop, then sweep the full center row.
            nearer_min = abs(pan - self.pan_min) <= abs(pan - self.pan_max)
            self._direction = 1 if nearer_min else -1
            self._seek_entry = True
            self._ready = True

        row_tilt = self.rows[self._row]
        if self._seek_entry:
            pan_goal = self.pan_min if self._direction > 0 else self.pan_max
        else:
            pan_goal = self.pan_max if self._direction > 0 else self.pan_min
        step = koopman_step_deg(
            pan,
            self.pan_min,
            self.pan_max,
            max_step,
            floor=SEARCH_KOOPMAN_FLOOR,
        )
        new_tilt = _move(tilt, row_tilt, step)
        tol = max(0.5, arrive_deg)
        if abs(new_tilt - row_tilt) > tol:
            return pan, new_tilt

        new_pan = _move(pan, pan_goal, step)
        if abs(new_pan - pan_goal) <= tol:
            if self._seek_entry:
                self._seek_entry = False
            else:
                self._row = (self._row + 1) % len(self.rows)
                self._direction *= -1
                logger.info(
                    "coverage row %d/%d tilt=%.0f°",
                    self._row + 1,
                    len(self.rows),
                    self.rows[self._row],
                )
        return new_pan, new_tilt
