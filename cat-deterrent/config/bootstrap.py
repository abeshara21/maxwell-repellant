"""Load cat_deterrent.ini into CAT_DETERRENT_* environment variables."""

from __future__ import annotations

import configparser
import os
from pathlib import Path

_LOADED = False
_DEFAULT_INI = Path(__file__).resolve().parent.parent / "cat_deterrent.ini"


def _ini_path() -> Path:
    custom = os.environ.get("CAT_DETERRENT_CONFIG", "").strip()
    if custom:
        return Path(custom).expanduser()
    return _DEFAULT_INI


def _set_env(name: str, value: str) -> None:
    if os.environ.get(name, "").strip():
        return
    os.environ[name] = value


def _opt(
    parser: configparser.ConfigParser,
    section: str,
    option: str,
    env: str,
) -> None:
    if not parser.has_option(section, option):
        return
    raw = parser.get(section, option, fallback="").strip()
    if raw == "":
        return
    _set_env(env, raw)


def ensure_loaded() -> Path | None:
    """Apply settings file once; existing env vars win. Returns path if loaded."""
    global _LOADED
    path = _ini_path()
    if _LOADED:
        return path if path.is_file() else None
    _LOADED = True
    if not path.is_file():
        return None

    parser = configparser.ConfigParser()
    parser.read(path, encoding="utf-8")

    _opt(parser, "platform", "profile", "CAT_DETERRENT_PROFILE")

    _opt(parser, "hardware", "pan_min", "CAT_DETERRENT_PAN_MIN")
    _opt(parser, "hardware", "pan_max", "CAT_DETERRENT_PAN_MAX")
    _opt(parser, "hardware", "tilt_min", "CAT_DETERRENT_TILT_MIN")
    _opt(parser, "hardware", "tilt_max", "CAT_DETERRENT_TILT_MAX")
    _opt(parser, "hardware", "pan_step", "CAT_DETERRENT_PAN_STEP")
    _opt(parser, "hardware", "tilt_step", "CAT_DETERRENT_TILT_STEP")
    _opt(parser, "hardware", "pump_burst_duration", "CAT_DETERRENT_PUMP_BURST_S")
    _opt(parser, "hardware", "relay_pin", "CAT_DETERRENT_RELAY_PIN")
    _opt(parser, "hardware", "relay_active_high", "CAT_DETERRENT_RELAY_ACTIVE_HIGH")

    _opt(parser, "vision", "detector", "CAT_DETERRENT_DETECTOR")
    _opt(parser, "vision", "imx500_model", "CAT_DETERRENT_IMX500_MODEL")
    _opt(parser, "vision", "imx500_bbox_norm", "CAT_DETERRENT_IMX500_BBOX_NORM")
    _opt(parser, "vision", "imx500_bbox_order", "CAT_DETERRENT_IMX500_BBOX_ORDER")
    _opt(parser, "vision", "imx500_postprocess", "CAT_DETERRENT_IMX500_POSTPROCESS")
    _opt(parser, "vision", "imx500_preserve_aspect", "CAT_DETERRENT_IMX500_PRESERVE_ASPECT")
    _opt(parser, "vision", "imx500_cats_only", "CAT_DETERRENT_IMX500_CATS_ONLY")
    _opt(parser, "vision", "det_conf", "CAT_DETERRENT_DET_CONF")
    _opt(parser, "vision", "yolo_model", "CAT_DETERRENT_YOLO_MODEL")
    _opt(parser, "vision", "yolox_size", "CAT_DETERRENT_YOLOX_SIZE")
    _opt(parser, "vision", "model_dir", "CAT_DETERRENT_MODEL_DIR")
    _opt(parser, "vision", "data_dir", "CAT_DETERRENT_DATA_DIR")
    _opt(parser, "vision", "max_clip_gb", "CAT_DETERRENT_MAX_CLIP_GB")
    _opt(parser, "vision", "detect_every", "CAT_DETERRENT_DETECT_EVERY")
    _opt(parser, "vision", "track_detect_every", "CAT_DETERRENT_TRACK_DETECT_EVERY")
    _opt(parser, "vision", "track_detect_while_track", "CAT_DETERRENT_TRACK_DETECT_WHILE_TRACK")
    _opt(parser, "vision", "detect_source", "CAT_DETERRENT_TRACK_DETECT_SOURCE")
    _opt(parser, "vision", "async_detect", "CAT_DETERRENT_ASYNC_DETECT")
    _opt(parser, "vision", "async_max_age_s", "CAT_DETERRENT_ASYNC_MAX_AGE_S")
    _opt(parser, "vision", "async_max_age_search_s", "CAT_DETERRENT_ASYNC_MAX_AGE_SEARCH_S")
    _opt(parser, "vision", "async_max_age_steady_s", "CAT_DETERRENT_ASYNC_MAX_AGE_STEADY_S")
    _opt(parser, "vision", "async_hit_max_age_s", "CAT_DETERRENT_ASYNC_HIT_MAX_AGE_S")
    _opt(parser, "vision", "async_submit_every", "CAT_DETERRENT_ASYNC_SUBMIT_EVERY")
    _opt(parser, "vision", "clip_min_s", "CAT_DETERRENT_CLIP_MIN_S")
    _opt(parser, "vision", "clip_max_s", "CAT_DETERRENT_CLIP_MAX_S")
    _opt(parser, "vision", "clip_tail_s", "CAT_DETERRENT_CLIP_TAIL_S")
    _opt(parser, "vision", "fast_track", "CAT_DETERRENT_FAST_TRACK")
    _opt(parser, "vision", "fast_track_fail_frames", "CAT_DETERRENT_FAST_TRACK_FAIL_FRAMES")

    _opt(parser, "camera", "width", "CAT_DETERRENT_CAM_WIDTH")
    _opt(parser, "camera", "height", "CAT_DETERRENT_CAM_HEIGHT")
    _opt(parser, "camera", "fps", "CAT_DETERRENT_CAM_FPS")
    _opt(parser, "camera", "lores_width", "CAT_DETERRENT_CAM_LORES_WIDTH")
    _opt(parser, "camera", "lores_height", "CAT_DETERRENT_CAM_LORES_HEIGHT")
    _opt(parser, "camera", "buffer_count", "CAT_DETERRENT_CAM_BUFFER_COUNT")
    _opt(parser, "camera", "exposure_us", "CAT_DETERRENT_CAM_EXPOSURE_US")
    _opt(parser, "camera", "pix_fmt", "CAT_DETERRENT_PIX_FMT")
    _opt(parser, "camera", "swap_rb", "CAT_DETERRENT_SWAP_RB")
    _opt(parser, "camera", "kind", "CAT_DETERRENT_CAMERA")

    _opt(parser, "tracking", "control_fps", "CAT_DETERRENT_CONTROL_FPS")
    _opt(parser, "tracking", "preview_fps", "CAT_DETERRENT_PREVIEW_FPS")
    _opt(parser, "tracking", "servo_hz", "CAT_DETERRENT_SERVO_HZ")
    _opt(parser, "tracking", "decouple_servos", "CAT_DETERRENT_DECOUPLE_SERVOS")

    _opt(parser, "aim", "kp_pan", "CAT_DETERRENT_AIM_KP_PAN")
    _opt(parser, "aim", "kp_tilt", "CAT_DETERRENT_AIM_KP_TILT")
    _opt(parser, "aim", "max_step_deg", "CAT_DETERRENT_AIM_MAX_STEP")
    _opt(parser, "aim", "max_step_far_deg", "CAT_DETERRENT_AIM_MAX_STEP_FAR")
    _opt(parser, "aim", "step_error_gain", "CAT_DETERRENT_AIM_STEP_ERROR_GAIN")
    _opt(parser, "aim", "deadband", "CAT_DETERRENT_AIM_DEADBAND")
    _opt(parser, "aim", "pid_enabled", "CAT_DETERRENT_AIM_PID")
    _opt(parser, "aim", "ki_pan", "CAT_DETERRENT_AIM_KI_PAN")
    _opt(parser, "aim", "ki_tilt", "CAT_DETERRENT_AIM_KI_TILT")
    _opt(parser, "aim", "kd_pan", "CAT_DETERRENT_AIM_KD_PAN")
    _opt(parser, "aim", "kd_tilt", "CAT_DETERRENT_AIM_KD_TILT")
    _opt(parser, "aim", "integral_clamp", "CAT_DETERRENT_AIM_INTEGRAL_CLAMP")
    _opt(parser, "aim", "lead_s", "CAT_DETERRENT_AIM_LEAD_S")
    _opt(parser, "aim", "pan_invert", "CAT_DETERRENT_PAN_AIM_INVERT")
    _opt(parser, "aim", "tilt_invert", "CAT_DETERRENT_TILT_AIM_INVERT")

    _opt(parser, "track_hold", "lost_target_s", "CAT_DETERRENT_LOST_TARGET_S")
    _opt(parser, "track_hold", "hold_s", "CAT_DETERRENT_TRACK_HOLD_S")
    _opt(parser, "track_hold", "miss_cycles", "CAT_DETERRENT_TRACK_MISS_CYCLES")
    _opt(parser, "track_hold", "coast_s", "CAT_DETERRENT_COAST_S")
    _opt(parser, "track_hold", "coast_gain", "CAT_DETERRENT_COAST_GAIN")
    _opt(parser, "search", "recenter_s", "CAT_DETERRENT_SEARCH_RECENTER_S")

    _opt(parser, "search", "enabled", "CAT_DETERRENT_SEARCH_ENABLED")
    _opt(parser, "search", "interval_s", "CAT_DETERRENT_SEARCH_INTERVAL_S")
    _opt(parser, "search", "dwell_s", "CAT_DETERRENT_SEARCH_DWELL_S")
    _opt(parser, "search", "pan_steps", "CAT_DETERRENT_SEARCH_PAN_STEPS")
    _opt(parser, "search", "tilt_levels", "CAT_DETERRENT_SEARCH_TILT_LEVELS")
    _opt(parser, "search", "tilt_angles", "CAT_DETERRENT_SEARCH_TILTS")
    _opt(parser, "search", "pattern", "CAT_DETERRENT_SEARCH_PATTERN")
    _opt(parser, "search", "max_step_deg", "CAT_DETERRENT_SEARCH_MAX_STEP")
    _opt(parser, "search", "imx500_max_step_deg", "CAT_DETERRENT_SEARCH_IMX500_MAX_STEP")
    _opt(parser, "search", "imx500_fov_dwell_s", "CAT_DETERRENT_SEARCH_IMX500_FOV_DWELL_S")
    _opt(parser, "search", "koopman_floor", "CAT_DETERRENT_SEARCH_KOOPMAN_FLOOR")
    _opt(parser, "search", "arrive_deg", "CAT_DETERRENT_SEARCH_ARRIVE_DEG")
    _opt(parser, "search", "square_first_half", "CAT_DETERRENT_SEARCH_SQUARE_HALF")
    _opt(parser, "search", "coverage_hfov", "CAT_DETERRENT_SEARCH_COVERAGE_HFOV")
    _opt(parser, "search", "coverage_vfov", "CAT_DETERRENT_SEARCH_COVERAGE_VFOV")
    _opt(parser, "search", "coverage_overlap", "CAT_DETERRENT_SEARCH_COVERAGE_OVERLAP")

    _opt(parser, "pump", "auto_enabled", "CAT_DETERRENT_PUMP_AUTO")
    _opt(parser, "pump", "cooldown_s", "CAT_DETERRENT_PUMP_COOLDOWN_S")
    _opt(parser, "pump", "lock_s", "CAT_DETERRENT_PUMP_LOCK_S")
    _opt(parser, "pump", "min_conf", "CAT_DETERRENT_PUMP_MIN_CONF")
    _opt(parser, "pump", "require_yolo", "CAT_DETERRENT_PUMP_REQUIRE_YOLO")

    return path


def config_file_path() -> Path:
    return _ini_path()