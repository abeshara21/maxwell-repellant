"""Map detection position in the image to pan/tilt servo adjustments."""

from __future__ import annotations

from dataclasses import dataclass

from control.config import (
    AIM_DEADBAND,
    AIM_INTEGRAL_CLAMP,
    AIM_KD_PAN,
    AIM_KD_TILT,
    AIM_KI_PAN,
    AIM_KI_TILT,
    AIM_KP_PAN,
    AIM_KP_TILT,
    AIM_LEAD_S,
    AIM_MAX_STEP_DEG,
    AIM_MAX_STEP_FAR_DEG,
    AIM_PID_ENABLED,
    AIM_STEP_ERROR_GAIN,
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


@dataclass
class AimPidState:
    """Per-tracker PID + velocity estimate for a moving target."""

    i_pan: float = 0.0
    i_tilt: float = 0.0
    last_ex: float = 0.0
    last_ey: float = 0.0
    last_t: float | None = None
    vx: float = 0.0
    vy: float = 0.0

    def reset(self) -> None:
        self.i_pan = 0.0
        self.i_tilt = 0.0
        self.last_ex = 0.0
        self.last_ey = 0.0
        self.last_t = None
        self.vx = 0.0
        self.vy = 0.0


def error_from_detection(det: Detection, frame_width: int, frame_height: int) -> AimError:
    norm = det.as_normalized(frame_width, frame_height)
    cx = float(norm["cx"])
    cy = float(norm["cy"])
    return AimError(ex=cx - 0.5, ey=cy - 0.5)


def _clamp_angle(angle: float, low: float, high: float) -> float:
    return max(low, min(high, angle))


def _step_limit_for_error(ex: float, ey: float) -> float:
    mag = max(abs(ex), abs(ey))
    scaled = AIM_MAX_STEP_DEG + mag * AIM_STEP_ERROR_GAIN
    return min(AIM_MAX_STEP_FAR_DEG, max(AIM_MAX_STEP_DEG, scaled))


def _clamp_step(delta: float, limit: float) -> float:
    return max(-limit, min(limit, delta))


def _lead_error(err: AimError, state: AimPidState) -> AimError:
    if AIM_LEAD_S <= 0:
        return err
    return AimError(
        ex=err.ex + AIM_LEAD_S * state.vx,
        ey=err.ey + AIM_LEAD_S * state.vy,
    )


def _update_velocity(state: AimPidState, err: AimError, now: float) -> tuple[float, float]:
    d_ex = 0.0
    d_ey = 0.0
    if state.last_t is not None:
        dt = now - state.last_t
        if dt >= 1e-3:
            d_ex = (err.ex - state.last_ex) / dt
            d_ey = (err.ey - state.last_ey) / dt
            alpha = 0.65
            state.vx = alpha * d_ex + (1 - alpha) * state.vx
            state.vy = alpha * d_ey + (1 - alpha) * state.vy
    state.last_ex = err.ex
    state.last_ey = err.ey
    state.last_t = now
    return d_ex, d_ey


def proportional_step(
    err: AimError,
    pan_deg: float,
    tilt_deg: float,
    *,
    step_scale: float = 1.0,
) -> tuple[float, float, bool]:
    """P-only aim (legacy)."""
    if err.on_target:
        return pan_deg, tilt_deg, True

    pan_sign = -1.0 if PAN_AIM_INVERT else 1.0
    tilt_sign = -1.0 if TILT_AIM_INVERT else 1.0
    limit = _step_limit_for_error(err.ex, err.ey)
    scale = max(0.0, step_scale)

    d_pan = _clamp_step(pan_sign * AIM_KP_PAN * err.ex * scale, limit * scale)
    d_tilt = _clamp_step(tilt_sign * AIM_KP_TILT * err.ey * scale, limit * scale)

    new_pan = _clamp_angle(pan_deg + d_pan, PAN_MIN, PAN_MAX)
    new_tilt = _clamp_angle(tilt_deg + d_tilt, TILT_MIN, TILT_MAX)
    return new_pan, new_tilt, False


def aim_step(
    err: AimError,
    pan_deg: float,
    tilt_deg: float,
    state: AimPidState,
    *,
    now: float,
    step_scale: float = 1.0,
) -> tuple[float, float, bool]:
    """
    PID aim with optional motion lead (for flow/YOLO bbox chase).

    Returns (new_pan, new_tilt, on_target).
    """
    d_ex, d_ey = _update_velocity(state, err, now)
    if err.on_target:
        state.i_pan *= 0.5
        state.i_tilt *= 0.5
        return pan_deg, tilt_deg, True

    if not AIM_PID_ENABLED:
        return proportional_step(err, pan_deg, tilt_deg, step_scale=step_scale)

    lead = _lead_error(err, state)
    limit = _step_limit_for_error(lead.ex, lead.ey)
    pan_sign = -1.0 if PAN_AIM_INVERT else 1.0
    tilt_sign = -1.0 if TILT_AIM_INVERT else 1.0

    state.i_pan = max(-AIM_INTEGRAL_CLAMP, min(AIM_INTEGRAL_CLAMP, state.i_pan + lead.ex))
    state.i_tilt = max(-AIM_INTEGRAL_CLAMP, min(AIM_INTEGRAL_CLAMP, state.i_tilt + lead.ey))

    d_pan = pan_sign * (
        AIM_KP_PAN * lead.ex + AIM_KI_PAN * state.i_pan + AIM_KD_PAN * d_ex
    )
    d_tilt = tilt_sign * (
        AIM_KP_TILT * lead.ey + AIM_KI_TILT * state.i_tilt + AIM_KD_TILT * d_ey
    )

    scale = max(0.0, step_scale)
    d_pan = _clamp_step(d_pan * scale, limit * scale)
    d_tilt = _clamp_step(d_tilt * scale, limit * scale)

    new_pan = _clamp_angle(pan_deg + d_pan, PAN_MIN, PAN_MAX)
    new_tilt = _clamp_angle(tilt_deg + d_tilt, TILT_MIN, TILT_MAX)
    return new_pan, new_tilt, False