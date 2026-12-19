"""Parse IMX500 (Raspberry Pi AI Camera) object-detection metadata to Detection."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from vision.config import COCO_CAT_CLASS_ID, DETECTION_CONFIDENCE, IMX500_CATS_ONLY
from vision.types import Detection

logger = logging.getLogger(__name__)

_last_noncat_hint = 0.0
_decode_warned = False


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
    cats_only: bool = IMX500_CATS_ONLY


def _normalize_label(name: str) -> str:
    return name.strip().lower().lstrip("-").strip()


def _label_is_cat(label: str) -> bool:
    return _normalize_label(label) in ("cat", "kitten")


def _cat_class_indices(labels: list[str] | None, fallback_id: int) -> set[int]:
    """Class indices that mean cat for this model (must use the full label table from the .rpk)."""
    indices: set[int] = {fallback_id}
    if not labels:
        return indices
    for idx, name in enumerate(labels):
        if name and _label_is_cat(name):
            indices.add(idx)
    return indices


def _class_name(labels: list[str] | None, cat_idx: int, default: str = "?") -> str:
    if labels and 0 <= cat_idx < len(labels):
        lab = labels[cat_idx]
        if lab and lab != "-":
            return lab
    return default


def _is_cat_detection(cat_idx: int, labels: list[str] | None, keep_cats: set[int]) -> bool:
    if cat_idx in keep_cats:
        return True
    if labels and 0 <= cat_idx < len(labels) and _label_is_cat(labels[cat_idx]):
        return True
    return False


def _leaf_tensor(tensor: Any) -> Any:
    import numpy as np

    arr = np.asarray(tensor)
    if arr.size == 0:
        return arr
    while arr.ndim >= 3:
        arr = arr[0]
    if arr.ndim == 2 and arr.shape[0] == 1 and arr.shape[1] != 4:
        arr = arr[0]
    return arr


def _get_np_outputs(imx500: Any, metadata: dict[str, Any]) -> list[Any] | None:
    outputs = imx500.get_outputs(metadata, add_batch=True)
    if outputs is not None:
        return list(outputs)
    outputs = imx500.get_outputs(metadata, add_batch=False)
    if outputs is None:
        return None
    return list(outputs)


def _decode_outputs(
    imx500: Any,
    metadata: dict[str, Any],
    opts: Imx500ParseOptions,
) -> tuple[Any, Any, Any] | None:
    import numpy as np

    np_outputs = _get_np_outputs(imx500, metadata)
    if np_outputs is None:
        return None
    input_w, input_h = imx500.get_input_size()

    if opts.postprocess == "nanodet":
        from picamera2.devices.imx500 import postprocess_nanodet_detection
        from picamera2.devices.imx500.postprocess import scale_boxes

        boxes, scores, classes = postprocess_nanodet_detection(
            outputs=np_outputs[0],
            conf=opts.threshold,
            iou_thres=opts.iou,
            max_out_dets=opts.max_detections,
        )[0]
        boxes = scale_boxes(boxes, 1, 1, input_h, input_w, False, False)
    else:
        if len(np_outputs) < 3:
            raise ValueError(f"expected >=3 IMX500 tensors, got {len(np_outputs)}")
        boxes = _leaf_tensor(np_outputs[0])
        scores = _leaf_tensor(np_outputs[1]).reshape(-1)
        classes = _leaf_tensor(np_outputs[2]).reshape(-1)
        if opts.bbox_normalization:
            boxes = boxes / float(input_h)
        if opts.bbox_order == "xy":
            boxes = boxes[:, [1, 0, 3, 2]]

    return boxes, scores, classes


def diagnose_imx500_frame(
    imx500: Any,
    picam2: Any,
    metadata: dict[str, Any],
    opts: Imx500ParseOptions,
) -> dict[str, Any]:
    """Low-level stats for imx500_probe (no cats_only filter on raw tensor stats)."""
    import numpy as np

    out: dict[str, Any] = {
        "outputs_none": True,
        "tensor_count": 0,
        "num_scores": 0,
        "max_score": 0.0,
        "max_class": -1,
        "max_label": "?",
        "valid_boxes": 0,
        "decode_error": None,
    }
    np_outputs = _get_np_outputs(imx500, metadata)
    if np_outputs is None:
        return out
    out["outputs_none"] = False
    out["tensor_count"] = len(np_outputs)
    try:
        decoded = _decode_outputs(imx500, metadata, opts)
        if decoded is None:
            return out
        boxes, scores, classes = decoded
        out["num_scores"] = int(scores.size)
        if scores.size:
            idx = int(np.argmax(scores))
            out["max_score"] = float(scores[idx])
            out["max_class"] = int(classes[idx])
            out["max_label"] = _class_name(opts.labels, out["max_class"])
        low = min(0.05, opts.threshold)
        labels = opts.labels or []
        for box, score, category in zip(boxes, scores, classes):
            if float(score) < low:
                continue
            try:
                coords = imx500.convert_inference_coords(box, metadata, picam2)
                x0, y0, x1, y1 = (int(round(v)) for v in coords)
                if x1 > x0 and y1 > y0:
                    out["valid_boxes"] = int(out["valid_boxes"]) + 1
            except Exception:
                continue
        out["cat_at_max"] = _is_cat_detection(
            out["max_class"],
            labels if labels else None,
            _cat_class_indices(labels if labels else None, opts.cat_class_id),
        )
    except Exception as exc:
        out["decode_error"] = str(exc)
    return out


def parse_imx500_metadata(
    imx500: Any,
    picam2: Any,
    metadata: dict[str, Any],
    opts: Imx500ParseOptions,
) -> list[Detection]:
    """Turn IMX500 output tensors in capture metadata into pixel bboxes on the main stream."""
    try:
        decoded = _decode_outputs(imx500, metadata, opts)
        if decoded is None:
            return []
        boxes, scores, classes = decoded
    except ImportError:
        return []
    except Exception as exc:
        global _decode_warned
        if not _decode_warned:
            _decode_warned = True
            logger.warning("imx500 decode failed: %s", exc)
        else:
            logger.debug("imx500 decode failed: %s", exc)
        return []

    labels = opts.labels or []
    keep_cats = _cat_class_indices(labels if labels else None, opts.cat_class_id)

    detections: list[Detection] = []
    skipped_non_cat: list[tuple[str, float]] = []

    for box, score, category in zip(boxes, scores, classes):
        conf = float(score)
        if conf < opts.threshold:
            continue
        cat_idx = int(category)
        is_cat = _is_cat_detection(cat_idx, labels if labels else None, keep_cats)
        if opts.cats_only and not is_cat:
            if len(skipped_non_cat) < 5:
                skipped_non_cat.append((_class_name(labels, cat_idx), conf))
            continue

        name = "cat" if is_cat else _class_name(labels, cat_idx, default="object")

        try:
            coords = imx500.convert_inference_coords(box, metadata, picam2)
        except Exception as exc:
            logger.debug("imx500 coord convert failed: %s", exc)
            continue

        x0, y0, x1, y1 = (int(round(v)) for v in coords)
        if x1 <= x0 or y1 <= y0:
            logger.debug(
                "imx500 skip degenerate box %s conf=%.2f class=%d",
                (x0, y0, x1, y1),
                conf,
                cat_idx,
            )
            continue
        detections.append(
            Detection(
                label=name,
                confidence=conf,
                x1=x0,
                y1=y0,
                x2=x1,
                y2=y1,
            )
        )

    global _last_noncat_hint
    if not detections and skipped_non_cat:
        now = time.monotonic()
        if now - _last_noncat_hint >= 10.0:
            _last_noncat_hint = now
            logger.info(
                "imx500: saw objects but no cat: %s — lower det_conf, check bbox_order/norm, "
                "or run: python tools/imx500_probe.py",
                skipped_non_cat,
            )

    return detections


def imx500_available() -> bool:
    try:
        from picamera2.devices import IMX500  # noqa: F401

        return True
    except ImportError:
        return False