#!/usr/bin/env python3
"""Download detector model files for cat_watch."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vision.config import MODEL_DIR
from vision.yolox_detector import OpenCvYoloxDetector


def main() -> int:
    import cv2

    if hasattr(cv2.dnn, "readNetFromCaffe"):
        try:
            from vision.mobilenet_detector import _ensure_models

            prototxt, weights = _ensure_models(MODEL_DIR)
            print(f"OK: {prototxt}")
            print(f"OK: {weights}")
            return 0
        except Exception as exc:
            print("MobileNet skip:", exc)

    # Initializing downloads YOLOX ONNX when needed (~34 MB)
    OpenCvYoloxDetector()
    print(f"OK: YOLOX in {MODEL_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())