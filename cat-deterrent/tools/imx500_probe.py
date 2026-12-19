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


def main() -> int:
    frames = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    cam = Imx500CameraStream()
    opts = cam._parse_opts
    assert opts is not None
    prev_cats_only = opts.cats_only
    opts.cats_only = False
    opts.max_detections = 20
    print(
        f"bbox_order={opts.bbox_order} norm={opts.bbox_normalization} "
        f"conf>={opts.threshold} labels={len(opts.labels or [])}"
    )
    print(f"Capturing {frames} frames (all classes)...")
    cats = 0
    try:
        for i in range(frames):
            ok, _, _ = cam.capture_raw()
            if not ok:
                continue
            dets = cam.pop_detections()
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
    if cats == 0:
        print(
            "No cat — try det_conf=0.25 in cat_deterrent.ini, confirm YOLO PP: "
            "imx500_bbox_norm=true and imx500_bbox_order=xy, or swap bbox_order to yx."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())