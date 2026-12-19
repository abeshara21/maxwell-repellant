"""Vision pipeline settings (camera, detector, clip storage)."""

from __future__ import annotations

import os
from pathlib import Path

from config.bootstrap import ensure_loaded

ensure_loaded()


def _bool_env(key: str, default: bool) -> bool:
    raw = os.environ.get(key, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


# COCO class id for "cat" in YOLO pretrained models
COCO_CAT_CLASS_ID = 15
# MobileNet-SSD (VOC) class index for "cat"
VOC_MOBILENET_CAT_CLASS_ID = 8

# auto | opencv | yolo | imx500  — imx500 = Raspberry Pi AI Camera (on-sensor infer)
DETECTOR_BACKEND = os.environ.get("CAT_DETERRENT_DETECTOR", "auto").strip().lower()

# standard | imx500 | auto  — auto uses imx500 when detector=imx500
CAMERA_KIND = os.environ.get("CAT_DETERRENT_CAMERA", "auto").strip().lower()
IMX500_MODEL_PATH = os.environ.get(
    "CAT_DETERRENT_IMX500_MODEL",
    "/usr/share/imx500-models/imx500_network_yolov8n_pp.rpk",
)
def _optional_bool_env(key: str) -> bool | None:
    raw = os.environ.get(key, "").strip().lower()
    if not raw:
        return None
    if raw in ("0", "false", "no", "off"):
        return False
    return raw in ("1", "true", "yes", "on")


IMX500_BBOX_NORMALIZATION = _optional_bool_env("CAT_DETERRENT_IMX500_BBOX_NORM")

_imx_order = os.environ.get("CAT_DETERRENT_IMX500_BBOX_ORDER", "").strip().lower()
IMX500_BBOX_ORDER: str | None = _imx_order if _imx_order in ("xy", "yx") else None
IMX500_POSTPROCESS = os.environ.get("CAT_DETERRENT_IMX500_POSTPROCESS", "").strip().lower()
IMX500_PRESERVE_ASPECT = _bool_env("CAT_DETERRENT_IMX500_PRESERVE_ASPECT", True)
IMX500_CATS_ONLY = _bool_env("CAT_DETERRENT_IMX500_CATS_ONLY", True)


def _imx500_active() -> bool:
    det = DETECTOR_BACKEND
    cam = CAMERA_KIND
    if det == "imx500" or cam == "imx500":
        return True
    if det == "auto" and cam == "imx500":
        return True
    return False


IMX500_ENABLED = _imx500_active()

MODEL_DIR = Path(os.environ.get("CAT_DETERRENT_MODEL_DIR", "data/models"))

DATA_DIR = Path(os.environ.get("CAT_DETERRENT_DATA_DIR", "data/clips"))

_default_max_gb = float(os.environ.get("CAT_DETERRENT_MAX_CLIP_GB", "1"))
MAX_STORAGE_BYTES = int(_default_max_gb * 1024**3)

DETECTION_CONFIDENCE = float(os.environ.get("CAT_DETERRENT_DET_CONF", "0.45"))
YOLO_MODEL_NAME = os.environ.get("CAT_DETERRENT_YOLO_MODEL", "yolov8n.pt")

# Camera capture (main stream)
CAMERA_WIDTH = int(os.environ.get("CAT_DETERRENT_CAM_WIDTH", "640"))
CAMERA_HEIGHT = int(os.environ.get("CAT_DETERRENT_CAM_HEIGHT", "480"))
CAMERA_FPS = int(os.environ.get("CAT_DETERRENT_CAM_FPS", "15"))

CAMERA_LORES_WIDTH = int(os.environ.get("CAT_DETERRENT_CAM_LORES_WIDTH", "320"))
CAMERA_LORES_HEIGHT = int(os.environ.get("CAT_DETERRENT_CAM_LORES_HEIGHT", "240"))
CAMERA_BUFFER_COUNT = int(os.environ.get("CAT_DETERRENT_CAM_BUFFER_COUNT", "2"))
_cam_exposure_raw = os.environ.get("CAT_DETERRENT_CAM_EXPOSURE_US", "").strip()
CAMERA_EXPOSURE_US: int | None = int(_cam_exposure_raw) if _cam_exposure_raw else None

# Run detector every N frames (Pi 3 CPU relief) — cat_watch
DETECT_EVERY_N_FRAMES = int(os.environ.get("CAT_DETERRENT_DETECT_EVERY", "2"))


def _default_track_detect_every() -> int:
    if IMX500_ENABLED:
        return 1
    raw = os.environ.get("CAT_DETERRENT_TRACK_DETECT_EVERY", "").strip()
    if raw:
        return max(1, int(raw))
    try:
        from hardware.platform import get_platform

        return 5 if get_platform().is_prototype else 3
    except Exception:
        return 5


TRACK_DETECT_EVERY_N_FRAMES = _default_track_detect_every()

# Sync YOLO interval while already tracking (moving cat); search uses TRACK_DETECT_EVERY_N_FRAMES.
TRACK_DETECT_EVERY_WHILE_TRACKING = max(
    1,
    int(os.environ.get("CAT_DETERRENT_TRACK_DETECT_WHILE_TRACK", "2")),
)

# cat_track YOLO input: hardware_lores | main_resize (same view as preview; resize only on infer frames)
_detect_src = os.environ.get("CAT_DETERRENT_TRACK_DETECT_SOURCE", "main_resize").strip().lower()
TRACK_DETECT_SOURCE = (
    _detect_src if _detect_src in ("hardware_lores", "main_resize") else "main_resize"
)

# YOLO on a background thread so the servo loop does not freeze during inference.
# Default off: sync detect matches a steady bench test; enable for smoother scan + hybrid sync.
ASYNC_DETECT = _bool_env("CAT_DETERRENT_ASYNC_DETECT", False)
# Legacy alias: max age while idle search is slewing (tight).
ASYNC_DETECT_MAX_AGE_S = float(os.environ.get("CAT_DETERRENT_ASYNC_MAX_AGE_S", "0.5"))
ASYNC_DETECT_MAX_AGE_SEARCH_S = float(
    os.environ.get("CAT_DETERRENT_ASYNC_MAX_AGE_SEARCH_S", str(ASYNC_DETECT_MAX_AGE_S))
)
# Looser limit when not searching (rig pointed at scene; Pi infer often >0.3s).
ASYNC_DETECT_MAX_AGE_STEADY_S = float(
    os.environ.get("CAT_DETERRENT_ASYNC_MAX_AGE_STEADY_S", "1.25")
)
# Always honour a cat hit younger than this (avoids dropping every result on a slow Pi).
ASYNC_DETECT_HIT_MAX_AGE_S = float(
    os.environ.get("CAT_DETERRENT_ASYNC_HIT_MAX_AGE_S", "1.5")
)
ASYNC_SUBMIT_EVERY_FRAMES = max(
    1, int(os.environ.get("CAT_DETERRENT_ASYNC_SUBMIT_EVERY", "1"))
)

CONTROL_FPS = int(
    os.environ.get("CAT_DETERRENT_CONTROL_FPS", str(min(CAMERA_FPS, 30)))
)
PREVIEW_FPS = int(os.environ.get("CAT_DETERRENT_PREVIEW_FPS", "12"))

# auto | flow | mosse | off
FAST_TRACK_MODE = os.environ.get("CAT_DETERRENT_FAST_TRACK", "auto").strip().lower()
FAST_TRACK_FAIL_FRAMES = int(os.environ.get("CAT_DETERRENT_FAST_TRACK_FAIL_FRAMES", "5"))

CLIP_MIN_SECONDS = float(os.environ.get("CAT_DETERRENT_CLIP_MIN_S", "2.0"))
CLIP_MAX_SECONDS = float(os.environ.get("CAT_DETERRENT_CLIP_MAX_S", "120.0"))
CLIP_TAIL_SECONDS = float(os.environ.get("CAT_DETERRENT_CLIP_TAIL_S", "3.0"))

# Cap metadata JSON samples per clip (bbox trail for labeling)
MAX_BBOX_SAMPLES_PER_CLIP = 300