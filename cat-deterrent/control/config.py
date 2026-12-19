"""Closed-loop aiming / tracking tuning."""

from __future__ import annotations

import os

from config.bootstrap import ensure_loaded

ensure_loaded()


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
AIM_KP_PAN = _float_env("CAT_DETERRENT_AIM_KP_PAN", 20.0)
AIM_KP_TILT = _float_env("CAT_DETERRENT_AIM_KP_TILT", 20.0)

AIM_MAX_STEP_DEG = _float_env("CAT_DETERRENT_AIM_MAX_STEP", 3.0)
AIM_MAX_STEP_FAR_DEG = _float_env("CAT_DETERRENT_AIM_MAX_STEP_FAR", 6.0)
# Extra °/frame per unit normalized error (scales with how far cat is from center).
AIM_STEP_ERROR_GAIN = _float_env("CAT_DETERRENT_AIM_STEP_ERROR_GAIN", 4.0)
AIM_DEADBAND = _float_env("CAT_DETERRENT_AIM_DEADBAND", 0.10)

AIM_PID_ENABLED = _bool_env("CAT_DETERRENT_AIM_PID", True)
AIM_KI_PAN = _float_env("CAT_DETERRENT_AIM_KI_PAN", 1.2)
AIM_KI_TILT = _float_env("CAT_DETERRENT_AIM_KI_TILT", 1.2)
AIM_KD_PAN = _float_env("CAT_DETERRENT_AIM_KD_PAN", 10.0)
AIM_KD_TILT = _float_env("CAT_DETERRENT_AIM_KD_TILT", 10.0)
AIM_INTEGRAL_CLAMP = _float_env("CAT_DETERRENT_AIM_INTEGRAL_CLAMP", 0.12)
# Seconds of bbox motion to lead the aim point (compensate servo/latency).
AIM_LEAD_S = _float_env("CAT_DETERRENT_AIM_LEAD_S", 0.15)

# Match mechanical mounting (manual_control pan left/right were swapped on rig)
PAN_AIM_INVERT = _bool_env("CAT_DETERRENT_PAN_AIM_INVERT", True)
TILT_AIM_INVERT = _bool_env("CAT_DETERRENT_TILT_AIM_INVERT", False)

def _default_track_hold_s() -> float:
    """Cover several sparse detect gaps (see DETECT_EVERY_N_FRAMES on Pi)."""
    try:
        from vision.config import CAMERA_FPS, IMX500_ENABLED, TRACK_DETECT_EVERY_N_FRAMES

        fps = max(CAMERA_FPS, 1)
        base = (TRACK_DETECT_EVERY_N_FRAMES * 4) / fps + 0.75
        if IMX500_ENABLED:
            return max(base, 2.5)
        return base
    except Exception:
        return 2.5


def _default_lost_target_s() -> float:
    """Extra idle after coast before lawnmower search (0 = search right after coast)."""
    return 0.0


def _default_coast_s() -> float:
    try:
        from vision.config import IMX500_ENABLED

        if IMX500_ENABLED:
            return 0.85
    except Exception:
        pass
    return 0.65


# After last trusted target (incl. held bbox), wait before search sweep
LOST_TARGET_S = _float_env("CAT_DETERRENT_LOST_TARGET_S", _default_lost_target_s())

# Continue toward last bbox / motion estimate before starting scan (blur dropout bridge)
COAST_S = _float_env("CAT_DETERRENT_COAST_S", _default_coast_s())
COAST_GAIN = _float_env("CAT_DETERRENT_COAST_GAIN", 0.55)

SERVO_HZ = _float_env("CAT_DETERRENT_SERVO_HZ", 50.0)


def _default_decouple_servos() -> bool:
    try:
        from vision.config import IMX500_ENABLED

        return IMX500_ENABLED
    except Exception:
        return True


DECOUPLE_SERVOS = _bool_env("CAT_DETERRENT_DECOUPLE_SERVOS", _default_decouple_servos())

# Reuse last bbox when inference skipped or briefly empty (default scales with DETECT_EVERY)
TRACK_HOLD_S = _float_env("CAT_DETERRENT_TRACK_HOLD_S", _default_track_hold_s())

def _default_track_miss_cycles() -> int:
    try:
        from vision.config import IMX500_ENABLED

        if IMX500_ENABLED:
            return 15
    except Exception:
        pass
    return 3


# Consecutive empty inference results before dropping held bbox (within hold window)
TRACK_MISS_CYCLES = int(_float_env("CAT_DETERRENT_TRACK_MISS_CYCLES", _default_track_miss_cycles()))


def _default_search_recenter_s() -> float:
    try:
        from vision.config import IMX500_ENABLED

        if IMX500_ENABLED:
            return 2.0
    except Exception:
        pass
    return 0.0


# After lost target, pan toward last bbox offset before resuming coverage (0 = off)
SEARCH_RECENTER_S = _float_env("CAT_DETERRENT_SEARCH_RECENTER_S", _default_search_recenter_s())

SEARCH_ENABLED = _bool_env("CAT_DETERRENT_SEARCH_ENABLED", True)
SEARCH_INTERVAL_S = _float_env("CAT_DETERRENT_SEARCH_INTERVAL_S", 1.0)
SEARCH_PAN_STEPS = int(_float_env("CAT_DETERRENT_SEARCH_PAN_STEPS", 5))
SEARCH_TILT_LEVELS = int(_float_env("CAT_DETERRENT_SEARCH_TILT_LEVELS", 3))
# Max pan/tilt degrees moved per control frame while slewing toward a search waypoint
SEARCH_MAX_STEP_DEG = _float_env("CAT_DETERRENT_SEARCH_MAX_STEP", 4.0)


def _default_search_koopman_floor() -> float:
    try:
        from vision.config import IMX500_ENABLED

        if IMX500_ENABLED:
            return 0.82
    except Exception:
        pass
    return 0.45


SEARCH_KOOPMAN_FLOOR = _float_env(
    "CAT_DETERRENT_SEARCH_KOOPMAN_FLOOR", _default_search_koopman_floor()
)
# Advance to next waypoint when within this many degrees of the current target
SEARCH_ARRIVE_DEG = _float_env("CAT_DETERRENT_SEARCH_ARRIVE_DEG", 2.0)
# Pause at each waypoint before moving to the next (seconds)
SEARCH_DWELL_S = _float_env("CAT_DETERRENT_SEARCH_DWELL_S", SEARCH_INTERVAL_S)
# Override tilt list, e.g. "40,90,140" — else levels are spread between TILT_MIN/MAX
SEARCH_TILT_ANGLES = os.environ.get("CAT_DETERRENT_SEARCH_TILTS", "10, 20, 30, 40").strip()
# coverage (center-first lawnmower) | square | spiral | sweep
SEARCH_PATTERN = os.environ.get("CAT_DETERRENT_SEARCH_PATTERN", "coverage").strip().lower()
SEARCH_SQUARE_FIRST_HALF = _float_env("CAT_DETERRENT_SEARCH_SQUARE_HALF", 0.0)
# Camera / AI camera FOV, used to space coverage rows and IMX500 search slew.
SEARCH_COVERAGE_HFOV = _float_env("CAT_DETERRENT_SEARCH_COVERAGE_HFOV", 62.2)
SEARCH_COVERAGE_VFOV = _float_env("CAT_DETERRENT_SEARCH_COVERAGE_VFOV", 48.8)
SEARCH_COVERAGE_OVERLAP = _float_env("CAT_DETERRENT_SEARCH_COVERAGE_OVERLAP", 0.25)


def effective_search_max_step_deg() -> float:
    """Slower sweep on IMX500 so a cat stays in FOV long enough to classify."""
    imx_cap = os.environ.get("CAT_DETERRENT_SEARCH_IMX500_MAX_STEP", "").strip()
    if imx_cap:
        return max(0.5, float(imx_cap))
    try:
        from vision.config import CONTROL_FPS, IMX500_ENABLED

        if IMX500_ENABLED:
            dwell = float(os.environ.get("CAT_DETERRENT_SEARCH_IMX500_FOV_DWELL_S", "1.35"))
            fps = max(CONTROL_FPS, 1)
            return max(0.75, SEARCH_COVERAGE_HFOV / (fps * dwell))
    except Exception:
        pass
    return SEARCH_MAX_STEP_DEG


SEARCH_STEP_DEG = effective_search_max_step_deg()

# Auto pump when cat is centered (off by default; enable with --fire or env)
PUMP_AUTO_ENABLED = _bool_env("CAT_DETERRENT_PUMP_AUTO", False)
PUMP_COOLDOWN_S = _float_env("CAT_DETERRENT_PUMP_COOLDOWN_S", 4.0)


def _default_pump_min_conf() -> float:
    try:
        from vision.config import DETECTION_CONFIDENCE

        return DETECTION_CONFIDENCE
    except Exception:
        return 0.45


PUMP_MIN_CONFIDENCE = _float_env("CAT_DETERRENT_PUMP_MIN_CONF", _default_pump_min_conf())
PUMP_ON_TARGET_HOLD_S = _float_env("CAT_DETERRENT_PUMP_LOCK_S", 0.35)
PUMP_REQUIRE_TRUSTED = _bool_env("CAT_DETERRENT_PUMP_REQUIRE_YOLO", True)
