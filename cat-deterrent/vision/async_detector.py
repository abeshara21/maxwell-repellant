"""Run cat detection off the control thread so servos keep moving."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

import numpy as np

from vision.bbox_scale import scale_detection
from vision.detector import CatDetector
from vision.types import Detection

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AsyncDetectResult:
    """One finished inference, tagged to the frame it was captured from."""

    frame_id: int
    captured_mono: float
    finished_mono: float
    detections: list[Detection]


class AsyncDetector:
    """
    Latest-frame detector.

    ``submit`` never blocks. One worker runs inference; newer submits replace
    the pending buffer. ``poll`` returns each completed result once.
    """

    def __init__(
        self,
        detector: CatDetector,
        *,
        main_width: int,
        main_height: int,
    ) -> None:
        self._detector = detector
        self._main_w = main_width
        self._main_h = main_height
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._pending: np.ndarray | None = None
        self._pending_id = 0
        self._pending_mono = 0.0
        self._result: AsyncDetectResult | None = None
        self._seq = 0
        self._seen = 0
        self._thread = threading.Thread(target=self._run, name="async-detect", daemon=True)
        self._thread.start()
        logger.info("AsyncDetector started (main %sx%s)", main_width, main_height)

    def submit(self, frame_bgr: np.ndarray, *, frame_id: int, captured_mono: float) -> None:
        with self._lock:
            self._pending = np.ascontiguousarray(frame_bgr).copy()
            self._pending_id = frame_id
            self._pending_mono = captured_mono
        self._wake.set()

    def poll(self) -> AsyncDetectResult | None:
        with self._lock:
            if self._seq == self._seen:
                return None
            self._seen = self._seq
            return self._result

    def close(self) -> None:
        self._stop.set()
        self._wake.set()
        self._thread.join(timeout=2.0)

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(timeout=0.25)
            if self._stop.is_set():
                return
            with self._lock:
                frame = self._pending
                frame_id = self._pending_id
                captured_mono = self._pending_mono
                self._pending = None
                if frame is None:
                    self._wake.clear()
            if frame is None:
                continue
            started = time.monotonic()
            try:
                raw = self._detector.detect(frame)
                height, width = frame.shape[:2]
                scaled = [
                    scale_detection(
                        det,
                        from_width=width,
                        from_height=height,
                        to_width=self._main_w,
                        to_height=self._main_h,
                    )
                    for det in raw
                ]
            except Exception:
                logger.exception("async detect failed")
                scaled = []
            finished = time.monotonic()
            with self._lock:
                self._result = AsyncDetectResult(
                    frame_id=frame_id,
                    captured_mono=captured_mono,
                    finished_mono=finished,
                    detections=scaled,
                )
                self._seq += 1
                infer_s = finished - started
                if infer_s > 0.45:
                    logger.debug("async infer %.2fs (frame_id=%d)", infer_s, frame_id)
                if self._pending is None:
                    self._wake.clear()