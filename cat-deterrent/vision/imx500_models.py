"""Locate installed IMX500 .rpk object-detection models on Raspberry Pi OS."""

from __future__ import annotations

import os
from pathlib import Path

IMX500_MODEL_DIR = Path("/usr/share/imx500-models")

# Prefer COCO object-detection networks with post-processing on the sensor.
_PREFERRED_NAMES = (
    "imx500_network_yolov8n_pp.rpk",
    "imx500_network_yolo11n_pp.rpk",
    "imx500_network_ssd_mobilenetv2_fpnlite_320x320_pp.rpk",
    "imx500_network_nanodet_plus_416x416_pp.rpk",
    "imx500_network_efficientdet_lite0_pp.rpk",
    "imx500_network_nanodet_plus_416x416.rpk",
)


def list_installed_models() -> list[Path]:
    if not IMX500_MODEL_DIR.is_dir():
        return []
    return sorted(IMX500_MODEL_DIR.glob("*.rpk"))


def resolve_imx500_model(configured: str) -> Path:
    """
    Return an existing .rpk path: configured (if present), else first known name, else any .rpk.
    """
    if configured.strip():
        path = Path(configured.strip())
        if path.is_file():
            return path

    for name in _PREFERRED_NAMES:
        candidate = IMX500_MODEL_DIR / name
        if candidate.is_file():
            return candidate

    installed = list_installed_models()
    if installed:
        return installed[0]

    if configured.strip():
        raise FileNotFoundError(_missing_model_message(Path(configured.strip())))
    raise FileNotFoundError(_missing_model_message(None))


def _missing_model_message(requested: Path | None) -> str:
    lines = [
        "No IMX500 neural network model (.rpk) found.",
        f"Install models: sudo apt install imx500-models   # or: sudo apt install imx500-all",
        f"Then list: ls -la {IMX500_MODEL_DIR}/",
    ]
    if requested is not None:
        lines.insert(1, f"Requested path missing: {requested}")
    installed = list_installed_models()
    if installed:
        lines.append("Installed .rpk files:")
        lines.extend(f"  {p.name}" for p in installed)
        lines.append(f"Set in cat_deterrent.ini: imx500_model = {installed[0]}")
    else:
        lines.append(f"Directory empty or missing: {IMX500_MODEL_DIR}")
    return "\n".join(lines)