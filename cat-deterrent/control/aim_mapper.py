"""Map detection position in the image to pan/tilt servo adjustments."""

from __future__ import annotations

from dataclasses import dataclass

from control.config import (
    AIM_DEADBAND,
    AIM_KP_PAN,
    AIM_KP_TILT,
    AIM_MAX_STEP_DEG,
    PAN_AIM_INVERT,
    TILT_AIM_INVERT,
)
from hardware.config import PAN_MAX, PAN_MIN, TILT_MAX, TILT_MIN
from vision.types import Detection


@dataclass(frozen=True)
class AimError:
    """Normalized offset from image center (0.5, 0.5)."""

    ex: float
    ey: float

    @property
    def on_target(self) -> bool:
        return abs(self.ex) <= AIM_DEADBAND and abs(self.ey) <= AIM_DEADBAND


def error_from_detection(det: Detection, frame_width: int, frame_height: int) -> AimError:
    norm = det.as_normalized(frame_width, frame_height)
    cx = float(norm["cx"])
    cy = float(norm["cy"])
    return AimError(ex=cx - 0.5, ey=cy - 0.5)


def _clamp_step(delta: float) -> float:
    limit = AIM_MAX_STEP_DEG
    return max(-limit, min(limit, delta))


def _clamp_angle(angle: float, low: float, high: float) -> float:
    return max(low, min(high, angle))


def proportional_step(
    err: AimError,
    pan_deg: float,
    tilt_deg: float,
) -> tuple[float, float, bool]:
    """
    Compute new pan/tilt from P-control on normalized error.

    Returns (new_pan, new_tilt, on_target).
    """
    if err.on_target:
        return pan_deg, tilt_deg, True

    pan_sign = -1.0 if PAN_AIM_INVERT else 1.0
    tilt_sign = -1.0 if TILT_AIM_INVERT else 1.0

    d_pan = _clamp_step(pan_sign * AIM_KP_PAN * err.ex)
    d_tilt = _clamp_step(tilt_sign * AIM_KP_TILT * err.ey)

    new_pan = _clamp_angle(pan_deg + d_pan, PAN_MIN, PAN_MAX)
    new_tilt = _clamp_angle(tilt_deg + d_tilt, TILT_MIN, TILT_MAX)
    return new_pan, new_tilt, False