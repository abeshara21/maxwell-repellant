"""Background thread keeps freshest main + lores frames for low-latency track."""

from __future__ import annotations

import logging
import threading
import time

import cv2
import numpy as np

from vision.camera import CameraStream
from vision.imx500_camera import Imx500CameraStream
from vision.types import Detection

logger = logging.getLogger(__name__)

CameraLike = CameraStream | Imx500CameraStream


class AsyncCameraStream:
    """Non-blocking latest-frame access over CameraStream.capture_raw()."""

    def __init__(self, camera: CameraLike) -> None:
        self._camera = camera
        self._lock = threading.Lock()
        self._main: np.ndarray | None = None
        self._lores: np.ndarray | None = None
        self._detections: list[Detection] = []
        self._main_ts = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="async-camera", daemon=True)
        self._thread.start()
        logger.info("AsyncCameraStream started (dual=%s)", camera.dual_stream)

    @property
    def width(self) -> int:
        return self._camera.width

    @property
    def height(self) -> int:
        return self._camera.height

    @property
    def lores_width(self) -> int:
        return self._camera.lores_width

    @property
    def lores_height(self) -> int:
        return self._camera.lores_height

    @property
    def fps(self) -> int:
        return self._camera.fps

    def _run(self) -> None:
        while not self._stop.is_set():
            ok, main, lores = self._camera.capture_raw()
            if ok:
                dets: list[Detection] = []
                if isinstance(self._camera, Imx500CameraStream):
                    dets = self._camera.pop_detections()
                with self._lock:
                    self._main = main
                    self._lores = lores
                    self._detections = dets
                    self._main_ts = time.monotonic()
            else:
                time.sleep(0.01)

    def read_latest(self) -> tuple[bool, np.ndarray, float]:
        """Main BGR copy and capture monotonic timestamp."""
        with self._lock:
            if self._main is None:
                blank = np.zeros((self.height, self.width, 3), dtype=np.uint8)
                return False, blank, 0.0
            return True, self._main.copy(), self._main_ts

    def read_latest_with_detections(
        self,
    ) -> tuple[bool, np.ndarray, float, list[Detection]]:
        with self._lock:
            if self._main is None:
                blank = np.zeros((self.height, self.width, 3), dtype=np.uint8)
                return False, blank, 0.0, []
            return True, self._main.copy(), self._main_ts, list(self._detections)

    def read_detect_frame(self) -> tuple[bool, np.ndarray]:
        """Lores BGR for detector, or resized main if no lores slot."""
        with self._lock:
            if self._lores is not None:
                return True, self._lores.copy()
            if self._main is None:
                return False, np.zeros(
                    (self.lores_height, self.lores_width, 3), dtype=np.uint8
                )
            return True, cv2.resize(
                self._main,
                (self.lores_width, self.lores_height),
                interpolation=cv2.INTER_AREA,
            )

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)
        self._camera.close()