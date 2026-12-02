"""Lightweight cat detection via OpenCV DNN MobileNet-SSD (VOC, no PyTorch)."""

from __future__ import annotations

import logging
import shutil
import urllib.error
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from vision.config import DETECTION_CONFIDENCE, MODEL_DIR, VOC_MOBILENET_CAT_CLASS_ID
from vision.types import Detection

logger = logging.getLogger(__name__)

# OpenCV dnn models.yml (5.x) — PINTO0309 mirror; chuanqi305/opencv_extra links often 404 now
_MODEL_BASE = (
    "https://github.com/PINTO0309/MobileNet-SSD-RealSense/raw/refs/heads/master/"
    "caffemodel/MobileNetSSD"
)

_PROTO_URLS = (f"{_MODEL_BASE}/MobileNetSSD_deploy.prototxt",)

_WEIGHTS_URLS = (f"{_MODEL_BASE}/MobileNetSSD_deploy.caffemodel",)

_BUNDLED_PROTO = (
    Path(__file__).resolve().parent.parent / "models" / "MobileNetSSD_deploy.prototxt"
)

_USER_AGENT = "cat-deterrent/1.0 (+https://github.com/abeshara21/maxwell-repellant)"


def _download_first(urls: tuple[str, ...], dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
            with urllib.request.urlopen(req, timeout=300) as resp:  # noqa: S310
                dest.write_bytes(resp.read())
            logger.info("downloaded %s from %s", dest.name, url)
            return
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
            errors.append(f"{url} → {exc}")
            logger.warning("download failed: %s", errors[-1])
    raise RuntimeError(
        f"Could not download {dest.name}. Tried:\n  - "
        + "\n  - ".join(errors)
        + f"\nManual: wget {_WEIGHTS_URLS[0]} -O {dest}"
    )


def _ensure_models(model_dir: Path) -> tuple[Path, Path]:
    model_dir.mkdir(parents=True, exist_ok=True)
    prototxt = model_dir / "MobileNetSSD_deploy.prototxt"
    weights = model_dir / "MobileNetSSD_deploy.caffemodel"

    if not prototxt.exists():
        if _BUNDLED_PROTO.is_file():
            shutil.copy2(_BUNDLED_PROTO, prototxt)
            logger.info("using bundled %s", _BUNDLED_PROTO)
        else:
            logger.info("fetching %s", prototxt.name)
            _download_first(_PROTO_URLS, prototxt)

    if not weights.exists():
        logger.info("fetching %s (~23 MB)", weights.name)
        _download_first(_WEIGHTS_URLS, weights)

    return prototxt, weights


class OpenCvMobilenetDetector:
    """MobileNet-SSD VOC; class 8 = cat."""

    def __init__(self, confidence: float = DETECTION_CONFIDENCE) -> None:
        self.confidence = confidence
        if not hasattr(cv2.dnn, "readNetFromCaffe"):
            raise RuntimeError(
                "OpenCV build has no Caffe support (readNetFromCaffe missing)"
            )
        prototxt, weights = _ensure_models(MODEL_DIR)
        self._net = cv2.dnn.readNetFromCaffe(str(prototxt), str(weights))
        logger.info("OpenCvMobilenetDetector loaded from %s", MODEL_DIR)

    def detect(self, frame_bgr: np.ndarray) -> list[Detection]:
        h, w = frame_bgr.shape[:2]
        blob = cv2.dnn.blobFromImage(
            cv2.resize(frame_bgr, (300, 300)),
            0.007843,
            (300, 300),
            127.5,
        )
        self._net.setInput(blob)
        raw = self._net.forward()

        out: list[Detection] = []
        for i in range(raw.shape[2]):
            conf = float(raw[0, 0, i, 2])
            class_id = int(raw[0, 0, i, 1])
            if class_id != VOC_MOBILENET_CAT_CLASS_ID or conf < self.confidence:
                continue
            x1 = int(raw[0, 0, i, 3] * w)
            y1 = int(raw[0, 0, i, 4] * h)
            x2 = int(raw[0, 0, i, 5] * w)
            y2 = int(raw[0, 0, i, 6] * h)
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w - 1, x2), min(h - 1, y2)
            out.append(
                Detection(
                    label="cat",
                    confidence=conf,
                    x1=x1,
                    y1=y1,
                    x2=x2,
                    y2=y2,
                )
            )
        return out