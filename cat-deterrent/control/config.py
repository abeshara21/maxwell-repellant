"""Closed-loop aiming / tracking tuning."""

from __future__ import annotations

import os


def _float_env(key: str, default: float) -> float:
    raw = os.environ.get(key, "").strip()
    if not raw:
        return default
    return float(raw)


def _bool_env(key: str, default: bool) -> bool:
    raw = os.environ.get(key, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


# Proportional gain: degrees of servo travel per unit normalized error (ex in [-0.5, 0.5])
AIM_KP_PAN = _float_env("CAT_DETERRENT_AIM_KP_PAN", 40.0)
AIM_KP_TILT = _float_env("CAT_DETERRENT_AIM_KP_TILT", 40.0)

AIM_MAX_STEP_DEG = _float_env("CAT_DETERRENT_AIM_MAX_STEP", 4.0)
AIM_DEADBAND = _float_env("CAT_DETERRENT_AIM_DEADBAND", 0.10)

# Match mechanical mounting (manual_control pan left/right were swapped on rig)
PAN_AIM_INVERT = _bool_env("CAT_DETERRENT_PAN_AIM_INVERT", True)
TILT_AIM_INVERT = _bool_env("CAT_DETERRENT_TILT_AIM_INVERT", False)

# After target lost, hold position (no return-to-center in v1)
LOST_TARGET_S = _float_env("CAT_DETERRENT_LOST_TARGET_S", 2.0)
