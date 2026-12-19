"""Parse IMX500 (Raspberry Pi AI Camera) object-detection metadata to Detection."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from vision.config import COCO_CAT_CLASS_ID, DETECTION_CONFIDENCE
from vision.types import Detection

logger = logging.getLogger(__name__)


@dataclass
class Imx500ParseOptions:
    threshold: float = DETECTION_CONFIDENCE
    iou: float = 0.65
    max_detections: int = 10
    bbox_normalization: bool = False
    bbox_order: str = "yx"  # yx | xy
    postprocess: str = ""  # "" | nanodet
    cat_class_id: int = COCO_CAT_CLASS_ID
    labels: list[str] | None = None


def _label_is_cat(label: str) -> bool:
    return label.strip().lower() in ("cat", "kitten")


def _cat_indices(labels: list[str] | None, fallback_id: int) -> set[int]:
    if not labels:
        return {fallback_id}
    out: set[int] = set()
    for idx, name in enumerate(labels):
        if _label_is_cat(name):
            out.add(idx)
    if not out:
        out.add(fallback_id)
    return out


def parse_imx500_metadata(
    imx500: Any,
    picam2: Any,
    metadata: dict[str, Any],
    opts: Imx500ParseOptions,
) -> list[Detection]:
    """Turn IMX500 output tensors in capture metadata into pixel bboxes on the main stream."""
    try:
        import numpy as np
    except ImportError:
        return []

    labels = opts.labels
    if labels is None:
        labels = []
    keep_cats = _cat_indices(labels, opts.cat_class_id)

    np_outputs = imx500.get_outputs(metadata, add_batch=True)
    input_w, input_h = imx500.get_input_size()
    if np_outputs is None:
        return []

    if opts.postprocess == "nanodet":
        from picamera2.devices.imx500.postprocess import scale_boxes

        from picamera2.devices.imx500 import postprocess_nanodet_detection

        boxes, scores, classes = postprocess_nanodet_detection(
            outputs=np_outputs[0],
            conf=opts.threshold,
            iou_thres=opts.iou,
            max_out_dets=opts.max_detections,
        )[0]
        boxes = scale_boxes(boxes, 1, 1, input_h, input_w, False, False)
    else:
        boxes = np_outputs[0][0]
        scores = np_outputs[1][0]
        classes = np_outputs[2][0]
        if opts.bbox_normalization:
            boxes = boxes / float(input_h)
        if opts.bbox_order == "xy":
            boxes = boxes[:, [1, 0, 3, 2]]

    detections: list[Detection] = []
    for box, score, category in zip(boxes, scores, classes):
        if float(score) < opts.threshold:
            continue
        cat_idx = int(category)
        if cat_idx not in keep_cats:
            continue
        name = "cat"
        if labels and 0 <= cat_idx < len(labels):
            name = labels[cat_idx] or name

        try:
            coords = imx500.convert_inference_coords(box, metadata, picam2)
        except Exception as exc:
            logger.debug("imx500 coord convert failed: %s", exc)
            continue

        x0, y0, x1, y1 = (int(round(v)) for v in coords)
        if x1 <= x0 or y1 <= y0:
            continue
        detections.append(
            Detection(
                label=name,
                confidence=float(score),
                x1=x0,
                y1=y0,
                x2=x1,
                y2=y1,
            )
        )

    return detections


def imx500_available() -> bool:
    try:
        from picamera2.devices import IMX500  # noqa: F401

        return True
    except ImportError:
        return False