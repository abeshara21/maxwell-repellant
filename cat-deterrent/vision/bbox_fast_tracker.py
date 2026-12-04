"""Lightweight bbox updates between heavy detector frames."""

from __future__ import annotations

import logging
from typing import Any, Literal

import cv2
import numpy as np

from vision.config import FAST_TRACK_FAIL_FRAMES, FAST_TRACK_MODE
from vision.types import Detection

logger = logging.getLogger(__name__)

TrackBackend = Literal["flow", "mosse", "off"]


def _iou(a: Detection, b: Detection) -> float:
    x1 = max(a.x1, b.x1)
    y1 = max(a.y1, b.y1)
    x2 = min(a.x2, b.x2)
    y2 = min(a.y2, b.y2)
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    if inter <= 0:
        return 0.0
    area_a = max(0, a.x2 - a.x1) * max(0, a.y2 - a.y1)
    area_b = max(0, b.x2 - b.x1) * max(0, b.y2 - b.y1)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _resolve_backend(mode: str) -> TrackBackend:
    m = mode.strip().lower()
    if m == "off":
        return "off"
    if m == "flow":
        return "flow"
    if m == "mosse":
        return "mosse"
    if hasattr(cv2, "legacy") and hasattr(cv2.legacy, "TrackerMOSSE_create"):
        return "mosse"
    return "flow"


class _FlowBackend:
    def __init__(self) -> None:
        self._prev_gray: np.ndarray | None = None
        self._pts: np.ndarray | None = None
        self._bbox: tuple[int, int, int, int] | None = None
        self._failures = 0

    def reset(self) -> None:
        self._prev_gray = None
        self._pts = None
        self._bbox = None
        self._failures = 0

    def _box_from_points(self, pts: np.ndarray) -> tuple[int, int, int, int]:
        xs = pts[:, 0, 0]
        ys = pts[:, 0, 1]
        margin = 4
        x1 = int(xs.min()) - margin
        y1 = int(ys.min()) - margin
        x2 = int(xs.max()) + margin
        y2 = int(ys.max()) + margin
        return x1, y1, x2, y2

    def init(self, frame_bgr: np.ndarray, det: Detection) -> None:
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        cx = (det.x1 + det.x2) / 2
        cy = (det.y1 + det.y2) / 2
        corners = np.array(
            [
                [det.x1, det.y1],
                [det.x2, det.y1],
                [det.x2, det.y2],
                [det.x1, det.y2],
                [cx, cy],
            ],
            dtype=np.float32,
        ).reshape(-1, 1, 2)
        self._prev_gray = gray
        self._pts = corners
        self._bbox = (det.x1, det.y1, det.x2, det.y2)
        self._failures = 0

    def update(self, frame_bgr: np.ndarray) -> tuple[int, int, int, int] | None:
        if self._prev_gray is None or self._pts is None:
            return None
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        next_pts, status, _ = cv2.calcOpticalFlowPyrLK(
            self._prev_gray, gray, self._pts, None, winSize=(21, 21), maxLevel=3
        )
        if next_pts is None or status is None:
            self._failures += 1
            self._prev_gray = gray
            return None

        good = status.reshape(-1) == 1
        if good.sum() < 3:
            self._failures += 1
            self._prev_gray = gray
            return None

        self._pts = next_pts[good].reshape(-1, 1, 2)
        self._bbox = self._box_from_points(self._pts)
        self._prev_gray = gray
        self._failures = 0
        return self._bbox


class _MosseBackend:
    def __init__(self) -> None:
        self._tracker: Any | None = None
        self._failures = 0

    def reset(self) -> None:
        self._tracker = None
        self._failures = 0

    def init(self, frame_bgr: np.ndarray, det: Detection) -> None:
        self._tracker = cv2.legacy.TrackerMOSSE_create()
        box = (det.x1, det.y1, det.x2 - det.x1, det.y2 - det.y1)
        self._tracker.init(frame_bgr, box)
        self._failures = 0

    def update(self, frame_bgr: np.ndarray) -> tuple[int, int, int, int] | None:
        if self._tracker is None:
            return None
        ok, box = self._tracker.update(frame_bgr)
        if not ok:
            self._failures += 1
            return None
        x, y, w, h = (int(v) for v in box)
        self._failures = 0
        return x, y, x + w, y + h


class BboxFastTracker:
    """Update cat bbox every frame between YOLOX runs."""

    def __init__(
        self,
        *,
        mode: str | None = None,
        fail_frames: int = FAST_TRACK_FAIL_FRAMES,
        min_iou_reinit: float = 0.15,
    ) -> None:
        self._backend_name = _resolve_backend(mode or FAST_TRACK_MODE)
        self._fail_limit = max(1, fail_frames)
        self._min_iou = min_iou_reinit
        self._flow = _FlowBackend()
        self._mosse = _MosseBackend()
        self._label = "cat"
        self._confidence = 0.0
        self._active = False
        self._fail_streak = 0
        self.last_source: str = "none"

    @property
    def enabled(self) -> bool:
        return self._backend_name != "off"

    @property
    def active(self) -> bool:
        return self._active

    def reset(self) -> None:
        self._flow.reset()
        self._mosse.reset()
        self._active = False
        self._fail_streak = 0
        self.last_source = "none"

    def init_from_detection(self, frame_bgr: np.ndarray, det: Detection) -> Detection:
        if not self.enabled:
            return det
        self._label = det.label
        self._confidence = det.confidence
        if self._backend_name == "mosse":
            self._mosse.init(frame_bgr, det)
        else:
            self._flow.init(frame_bgr, det)
        self._active = True
        self._fail_streak = 0
        self.last_source = "yolo"
        return det

    def update(
        self, frame_bgr: np.ndarray, *, frame_width: int, frame_height: int
    ) -> Detection | None:
        if not self.enabled or not self._active:
            return None

        h, w = frame_bgr.shape[:2]
        raw_box: tuple[int, int, int, int] | None = None
        if self._backend_name == "mosse":
            raw_box = self._mosse.update(frame_bgr)
            self.last_source = "mosse"
        else:
            raw_box = self._flow.update(frame_bgr)
            self.last_source = "flow"

        if raw_box is None:
            self._fail_streak += 1
            if self._fail_streak >= self._fail_limit:
                self.reset()
            return None

        x1, y1, x2, y2 = raw_box
        x1 = max(0, min(w - 1, x1))
        y1 = max(0, min(h - 1, y1))
        x2 = max(0, min(w, x2))
        y2 = max(0, min(h, y2))
        if x2 <= x1 or y2 <= y1:
            self._fail_streak += 1
            if self._fail_streak >= self._fail_limit:
                self.reset()
            return None

        self._fail_streak = 0
        return Detection(
            label=self._label,
            confidence=self._confidence,
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
        )

    def should_reinit(self, yolo_det: Detection, fast_det: Detection | None) -> bool:
        if fast_det is None:
            return True
        return _iou(yolo_det, fast_det) < self._min_iou