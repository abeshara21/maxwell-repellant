"""Phase 3: closed-loop aiming from vision to servos."""

from control.aim_mapper import AimError, error_from_detection, proportional_step
from control.closed_loop import ClosedLoopTracker
from control.config import (
    AIM_DEADBAND,
    AIM_KP_PAN,
    AIM_KP_TILT,
    AIM_MAX_STEP_DEG,
    LOST_TARGET_S,
    PAN_AIM_INVERT,
    TILT_AIM_INVERT,
)

__all__ = [
    "AIM_DEADBAND",
    "AIM_KP_PAN",
    "AIM_KP_TILT",
    "AIM_MAX_STEP_DEG",
    "AimError",
    "ClosedLoopTracker",
    "LOST_TARGET_S",
    "PAN_AIM_INVERT",
    "TILT_AIM_INVERT",
    "error_from_detection",
    "proportional_step",
]