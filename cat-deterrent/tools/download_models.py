#!/usr/bin/env python3
"""Download MobileNet-SSD files for cat_watch (offline-friendly)."""

from __future__ import annotations

import sys
from pathlib import Path

# allow running from repo root
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vision.config import MODEL_DIR
from vision.mobilenet_detector import _ensure_models


def main() -> int:
    prototxt, weights = _ensure_models(MODEL_DIR)
    print(f"OK: {prototxt}")
    print(f"OK: {weights}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())