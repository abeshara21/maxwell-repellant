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

# After target lost, hold position briefly before starting a search sweep
LOST_TARGET_S = _float_env("CAT_DETERRENT_LOST_TARGET_S", 2.0)

SEARCH_ENABLED = _bool_env("CAT_DETERRENT_SEARCH_ENABLED", True)
SEARCH_INTERVAL_S = _float_env("CAT_DETERRENT_SEARCH_INTERVAL_S", 2.0)
SEARCH_PAN_STEPS = int(_float_env("CAT_DETERRENT_SEARCH_PAN_STEPS", 5))
SEARCH_TILT_LEVELS = int(_float_env("CAT_DETERRENT_SEARCH_TILT_LEVELS", 3))
# Override tilt list, e.g. "40,90,140" — else levels are spread between TILT_MIN/MAX
SEARCH_TILT_ANGLES = os.environ.get("CAT_DETERRENT_SEARCH_TILTS", "").strip()
