"""YOLOX ONNX cat detector via cv2.dnn.readNet (no Caffe / PyTorch).

Adapted from OpenCV Zoo object_detection_yolox (Apache 2.0).
"""

from __future__ import annotations

import logging
import os
import urllib.error
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from hardware.platform import get_platform
from vision.config import COCO_CAT_CLASS_ID, DETECTION_CONFIDENCE, MODEL_DIR
from vision.types import Detection

logger = logging.getLogger(__name__)

_ONNX_URL = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/"
    "models/object_detection_yolox/object_detection_yolox_2022nov.onnx"
)
_ONNX_NAME = "object_detection_yolox_2022nov.onnx"
_USER_AGENT = "cat-deterrent/1.0"

YOLOX_INPUT_SIZE = int(os.environ.get("CAT_DETERRENT_YOLOX_SIZE", "0"))


def _default_input_size() -> int:
    if YOLOX_INPUT_SIZE > 0:
        return YOLOX_INPUT_SIZE
    if get_platform().is_prototype:
        return 416
    return 640


def _download_onnx(dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(_ONNX_URL, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=600) as resp:  # noqa: S310
        dest.write_bytes(resp.read())
    logger.info("downloaded %s (~34 MB)", dest.name)


class _YoloXNet:
    """Minimal OpenCV Zoo YoloX wrapper."""

    def __init__(
        self,
        model_path: Path,
        input_size: int,
        conf_threshold: float,
        nms_threshold: float = 0.5,
        obj_threshold: float = 0.4,
    ) -> None:
        self.num_classes = 80
        self.net = cv2.dnn.readNet(str(model_path))
        self.input_size = (input_size, input_size)
        self.conf_threshold = conf_threshold
        self.nms_threshold = nms_threshold
        self.obj_threshold = obj_threshold
        self.strides = [8, 16, 32]
        self._generate_anchors()

    def _generate_anchors(self) -> None:
        grids: list[np.ndarray] = []
        expanded_strides: list[np.ndarray] = []
        for stride in self.strides:
            hsize = self.input_size[0] // stride
            wsize = self.input_size[1] // stride
            xv, yv = np.meshgrid(np.arange(hsize), np.arange(wsize))
            grid = np.stack((xv, yv), 2).reshape(1, -1, 2)
            grids.append(grid)
            shape = grid.shape[:2]
            expanded_strides.append(np.full((*shape, 1), stride))
        self.grids = np.concatenate(grids, 1)
        self.expanded_strides = np.concatenate(expanded_strides, 1)

    def infer(self, rgb_image: np.ndarray) -> np.ndarray:
        blob = np.transpose(rgb_image, (2, 0, 1))[np.newaxis, :, :, :]
        self.net.setInput(blob)
        outs = self.net.forward(self.net.getUnconnectedOutLayersNames())
        return self._postprocess(outs[0])

    def _postprocess(self, outputs: np.ndarray) -> np.ndarray:
        dets = outputs[0]
        dets[:, :2] = (dets[:, :2] + self.grids) * self.expanded_strides
        dets[:, 2:4] = np.exp(dets[:, 2:4]) * self.expanded_strides

        boxes = dets[:, :4]
        boxes_xywh = np.ones_like(boxes)
        boxes_xywh[:, 0] = boxes[:, 0] - boxes[:, 2] / 2.0
        boxes_xywh[:, 1] = boxes[:, 1] - boxes[:, 3] / 2.0
        boxes_xywh[:, 2] = boxes[:, 2]
        boxes_xywh[:, 3] = boxes[:, 3]

        scores = dets[:, 4:5] * dets[:, 5:]
        max_scores = np.amax(scores, axis=1)
        max_scores_idx = np.argmax(scores, axis=1)

        obj_mask = dets[:, 4] >= self.obj_threshold
        boxes_xywh = boxes_xywh[obj_mask]
        max_scores = max_scores[obj_mask]
        max_scores_idx = max_scores_idx[obj_mask]

        if len(boxes_xywh) == 0:
            return np.array([])

        if hasattr(cv2.dnn, "NMSBoxesBatched"):
            keep = cv2.dnn.NMSBoxesBatched(
                boxes_xywh.tolist(),
                max_scores.tolist(),
                max_scores_idx.tolist(),
                self.conf_threshold,
                self.nms_threshold,
            )
        else:
            keep = cv2.dnn.NMSBoxes(
                boxes_xywh.tolist(),
                max_scores.tolist(),
                self.conf_threshold,
                self.nms_threshold,
            )

        candidates = np.concatenate(
            [boxes_xywh, max_scores[:, None], max_scores_idx[:, None]], axis=1
        )
        if len(keep) == 0:
            return np.array([])
        keep_idx = [int(k) for k in keep]
        return candidates[keep_idx]


def _letterbox(
    src: np.ndarray, target: int
) -> tuple[np.ndarray, float]:
    padded = np.ones((target, target, 3), dtype=np.float32) * 114.0
    ratio = min(target / src.shape[0], target / src.shape[1])
    new_w = int(src.shape[1] * ratio)
    new_h = int(src.shape[0] * ratio)
    resized = cv2.resize(src, (new_w, new_h), interpolation=cv2.INTER_LINEAR).astype(
        np.float32
    )
    padded[:new_h, :new_w] = resized
    return padded, ratio


class OpenCvYoloxDetector:
    """COCO detector; filters to cat (class 15)."""

    def __init__(self, confidence: float = DETECTION_CONFIDENCE) -> None:
        self.confidence = confidence
        self._input_size = _default_input_size()
        onnx_path = MODEL_DIR / _ONNX_NAME
        if not onnx_path.exists():
            logger.info("fetching YOLOX onnx (~34 MB)")
            try:
                _download_onnx(onnx_path)
            except urllib.error.URLError as exc:
                raise RuntimeError(
                    f"Failed to download YOLOX model: {exc}\nManual: wget {_ONNX_URL} -O {onnx_path}"
                ) from exc
        self._model = _YoloXNet(
            onnx_path, self._input_size, confidence, obj_threshold=confidence * 0.8
        )
        logger.info("OpenCvYoloxDetector %s input=%s", _ONNX_NAME, self._input_size)

    def detect(self, frame_bgr: np.ndarray) -> list[Detection]:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB).astype(np.float32)
        lettered, ratio = _letterbox(rgb, self._input_size)
        preds = self._model.infer(lettered)
        if preds is None or len(preds) == 0:
            return []

        h_orig, w_orig = frame_bgr.shape[:2]
        out: list[Detection] = []
        for row in preds:
            x0, y0, w, h = row[:4] / ratio
            score = float(row[4])
            cls_id = int(row[5])
            if cls_id != COCO_CAT_CLASS_ID or score < self.confidence:
                continue
            x1 = int(max(0, x0))
            y1 = int(max(0, y0))
            x2 = int(min(w_orig - 1, x0 + w))
            y2 = int(min(h_orig - 1, y0 + h))
            out.append(
                Detection(
                    label="cat",
                    confidence=score,
                    x1=x1,
                    y1=y1,
                    x2=x2,
                    y2=y2,
                )
            )
        return out