"""Map detections between stream resolutions (shared FOV)."""

from __future__ import annotations

from vision.types import Detection


def scale_detection(
    det: Detection,
    *,
    from_width: int,
    from_height: int,
    to_width: int,
    to_height: int,
) -> Detection:
    if from_width <= 0 or from_height <= 0:
        raise ValueError("from dimensions must be positive")
    sx = to_width / from_width
    sy = to_height / from_height
    return Detection(
        label=det.label,
        confidence=det.confidence,
        x1=int(det.x1 * sx),
        y1=int(det.y1 * sy),
        x2=int(det.x2 * sx),
        y2=int(det.y2 * sy),
    )