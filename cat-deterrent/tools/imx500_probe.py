#!/usr/bin/env python3
"""Print all IMX500 detections for a few seconds (debug cat-not-found issues)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.bootstrap import ensure_loaded

ensure_loaded()

from vision.imx500_camera import Imx500CameraStream
from vision.config import IMX500_MODEL_PATH
from vision.imx500_models import resolve_imx500_model
from vision.imx500_parse import diagnose_imx500_frame


def main() -> int:
    frames = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    model_path = resolve_imx500_model(IMX500_MODEL_PATH)
    cam = Imx500CameraStream(model_path=model_path)
    opts = cam._parse_opts
    assert opts is not None
    prev_cats_only = opts.cats_only
    opts.cats_only = False
    opts.max_detections = 20
    opts.threshold = min(opts.threshold, 0.15)
    print(f"model: {model_path.name}")
    print(
        f"postprocess={opts.postprocess!r} bbox_order={opts.bbox_order} "
        f"norm={opts.bbox_normalization} conf>={opts.threshold} labels={len(opts.labels or [])}"
    )
    print(f"Capturing {frames} frames (all classes)...")
    cats = 0
    none_outputs = 0
    try:
        for i in range(frames):
            ok, _, _ = cam.capture_raw()
            if not ok:
                continue
            dets = cam.pop_detections()
            if i % 15 == 0 and cam._picam is not None and cam._imx500 is not None:
                req = cam._picam.capture_request()
                try:
                    meta = req.get_metadata()
                    diag = diagnose_imx500_frame(cam._imx500, cam._picam, meta, opts)
                finally:
                    req.release()
                if diag["outputs_none"]:
                    none_outputs += 1
                print(
                    f"diag @{i}: tensors={diag['tensor_count']} "
                    f"max={diag['max_label']}@{diag['max_score']:.3f} "
                    f"valid_boxes={diag['valid_boxes']} "
                    + (
                        f"decode_err={diag['decode_error']}"
                        if diag.get("decode_error")
                        else ""
                    )
                )
            cat_n = sum(1 for d in dets if d.label.lower().startswith("cat"))
            cats += cat_n
            if dets:
                parts = [f"{d.label}@{d.confidence:.2f}" for d in dets[:10]]
                print(f"frame {i}: {', '.join(parts)}")
            time.sleep(0.05)
    finally:
        opts.cats_only = prev_cats_only
        cam.close()
    print(f"Done. cat boxes in run: {cats}")
    if none_outputs > 3:
        print(
            "IMX500 tensors often None at first — wait 1–2 min after start, or reboot once "
            "after imx500-all install."
        )
    if cats == 0:
        print(
            "Still no cat — set in cat_deterrent.ini for YOLO PP only: "
            "imx500_bbox_norm=true imx500_bbox_order=xy ; or leave bbox keys empty for auto. "
            "Try det_conf=0.15 and point at a large clear cat photo."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())