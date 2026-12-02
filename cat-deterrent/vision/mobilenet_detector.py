"""Lightweight cat detection via OpenCV DNN MobileNet-SSD (VOC, no PyTorch)."""

from __future__ import annotations

import logging
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from vision.config import DETECTION_CONFIDENCE, MODEL_DIR, VOC_MOBILENET_CAT_CLASS_ID
from vision.types import Detection

logger = logging.getLogger(__name__)

_PROTO_URL = (
    "https://raw.githubusercontent.com/chuanqi305/MobileNet-SSD/master/"
    "MobileNetSSD_deploy.prototxt"
)
_WEIGHTS_URL = (
    "https://github.com/chuanqi305/MobileNet-SSD/raw/master/"
    "mobilenet_iter_73000.caffemodel"
)


def _ensure_models(model_dir: Path) -> tuple[Path, Path]:
    model_dir.mkdir(parents=True, exist_ok=True)
    prototxt = model_dir / "MobileNetSSD_deploy.prototxt"
    weights = model_dir / "mobilenet_iter_73000.caffemodel"
    for path, url in ((prototxt, _PROTO_URL), (weights, _WEIGHTS_URL)):
        if not path.exists():
            logger.info("downloading %s", path.name)
            urllib.request.urlretrieve(url, path)  # noqa: S310
    return prototxt, weights


class OpenCvMobilenetDetector:
    """MobileNet-SSD VOC; class 8 = cat."""

    def __init__(self, confidence: float = DETECTION_CONFIDENCE) -> None:
        self.confidence = confidence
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