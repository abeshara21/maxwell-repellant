"""Cat detection and localization (OpenCV DNN default; optional YOLO)."""

from __future__ import annotations

import logging
from typing import Any, Literal

import cv2

from hardware.platform import get_platform, should_use_mock
from vision.config import (
    COCO_CAT_CLASS_ID,
    DETECTION_CONFIDENCE,
    DETECTOR_BACKEND,
    YOLO_MODEL_NAME,
)
from vision.types import Detection

logger = logging.getLogger(__name__)

DetectorBackend = Literal["auto", "opencv", "yolo", "imx500"]


def _ultralytics_available() -> bool:
    try:
        import ultralytics  # noqa: F401

        return True
    except ImportError:
        return False


def _resolve_backend(requested: str) -> str:
    if requested == "imx500":
        return "imx500"
    if requested == "auto":
        try:
            from vision.config import IMX500_ENABLED

            if IMX500_ENABLED:
                return "imx500"
        except Exception:
            pass
        if _ultralytics_available():
            return "yolo"
        return "opencv"
    if requested == "yolo" and not _ultralytics_available():
        raise RuntimeError(
            "CAT_DETERRENT_DETECTOR=yolo but ultralytics is not installed. "
            "Use opencv (default) or pip install -r requirements-vision-yolo.txt"
        )
    return requested


class _Imx500Backend:
    """Inference runs on the AI Camera; cat_track reads boxes from capture metadata."""

    def __init__(self, confidence: float) -> None:
        self.confidence = confidence
        logger.info("CatDetector imx500 (on-sensor); confidence threshold %.2f", confidence)

    def detect(self, frame_bgr) -> list[Detection]:
        return []


class _YoloBackend:
    def __init__(self, confidence: float, model_name: str, imgsz: int) -> None:
        from ultralytics import YOLO

        self.confidence = confidence
        self._imgsz = imgsz
        self._model = YOLO(model_name)
        logger.info("CatDetector YOLO %s imgsz=%s", model_name, imgsz)

    def detect(self, frame_bgr: np.ndarray) -> list[Detection]:
        results = self._model.predict(
            source=frame_bgr,
            imgsz=self._imgsz,
            conf=self.confidence,
            classes=[COCO_CAT_CLASS_ID],
            verbose=False,
        )
        if not results:
            return []
        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            return []

        detections: list[Detection] = []
        xyxy = boxes.xyxy.cpu().numpy()
        confs = boxes.conf.cpu().numpy()
        for (x1, y1, x2, y2), conf in zip(xyxy, confs, strict=True):
            detections.append(
                Detection(
                    label="cat",
                    confidence=float(conf),
                    x1=int(x1),
                    y1=int(y1),
                    x2=int(x2),
                    y2=int(y2),
                )
            )
        return detections


def _create_opencv_detector(confidence: float) -> tuple[Any, str]:
    """Prefer MobileNet Caffe when available; else YOLOX ONNX (pip opencv-headless)."""
    if hasattr(cv2.dnn, "readNetFromCaffe"):
        try:
            from vision.mobilenet_detector import OpenCvMobilenetDetector

            return OpenCvMobilenetDetector(confidence), "opencv-mobilenet"
        except Exception as exc:
            logger.warning("MobileNet Caffe failed (%s); using YOLOX ONNX", exc)
    from vision.yolox_detector import OpenCvYoloxDetector

    return OpenCvYoloxDetector(confidence), "opencv-yolox"


class CatDetector:
    """Runs cat detection; defaults to OpenCV DNN on Pi (no PyTorch)."""

    def __init__(
        self,
        mock: bool | None = None,
        confidence: float = DETECTION_CONFIDENCE,
        model_name: str = YOLO_MODEL_NAME,
        backend: str | None = None,
    ) -> None:
        self.confidence = confidence
        self._mock = should_use_mock(mock)
        self._impl: Any = None
        self._backend = "mock"

        if self._mock:
            logger.info("CatDetector mock mode (no inference)")
            return

        resolved = _resolve_backend((backend or DETECTOR_BACKEND).lower())
        if resolved == "imx500":
            self._impl = _Imx500Backend(confidence)
            self._backend = "imx500"
        elif resolved == "yolo":
            self._impl = _YoloBackend(
                confidence, model_name, get_platform().detector_input_size
            )
            self._backend = "yolo"
        else:
            self._impl, self._backend = _create_opencv_detector(confidence)
        logger.info("CatDetector backend=%s conf=%.2f", self._backend, confidence)

    @property
    def backend(self) -> str:
        return self._backend

    def detect(self, frame_bgr: np.ndarray) -> list[Detection]:
        if self._mock:
            return []
        assert self._impl is not None
        return self._impl.detect(frame_bgr)