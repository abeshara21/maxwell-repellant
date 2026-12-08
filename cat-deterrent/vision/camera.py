"""Camera capture via picamera2 (Pi) or OpenCV fallback."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from hardware.platform import get_platform, should_use_mock
from vision.config import (
    CAMERA_BUFFER_COUNT,
    CAMERA_EXPOSURE_US,
    CAMERA_FPS,
    CAMERA_HEIGHT,
    CAMERA_LORES_HEIGHT,
    CAMERA_LORES_WIDTH,
    CAMERA_WIDTH,
)

logger = logging.getLogger(__name__)


def _picam_frame_to_bgr(frame: np.ndarray, *, is_yuv: bool = False) -> np.ndarray:
    """Map picamera2 stream to OpenCV BGR (preview / overlay)."""
    if is_yuv:
        return cv2.cvtColor(frame, cv2.COLOR_YUV420p2BGR)
    mode = os.environ.get("CAT_DETERRENT_SWAP_RB", "auto").strip().lower()
    if mode in ("0", "false", "no"):
        return frame
    if mode in ("1", "true", "yes"):
        return cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
    # auto: no swap — set swap_rb = 1 if preview is red/blue tinted vs rpicam-hello
    return frame


def _picam_controls(fps: int) -> dict[str, Any]:
    controls: dict[str, Any] = {"FrameRate": fps, "AwbEnable": True}
    if CAMERA_EXPOSURE_US is not None:
        controls["AeEnable"] = False
        controls["ExposureTime"] = CAMERA_EXPOSURE_US
    return controls


class CameraStream:
    """BGR frame source for cat watch / cat track."""

    def __init__(
        self,
        width: int = CAMERA_WIDTH,
        height: int = CAMERA_HEIGHT,
        fps: int = CAMERA_FPS,
        mock: bool | None = None,
        video_file: Path | None = None,
        *,
        dual_stream: bool = False,
    ) -> None:
        self.width = width
        self.height = height
        self.fps = fps
        self.video_file = video_file
        self.dual_stream = dual_stream
        self.lores_width = CAMERA_LORES_WIDTH
        self.lores_height = CAMERA_LORES_HEIGHT
        self._use_mock = should_use_mock(mock) or video_file is not None
        self._backend: str = "none"
        self._picam: Any = None
        self._cap: Any = None
        self._picam_pixel_format = "RGB888"
        self._picam_lores_yuv = False
        self._open()

    @property
    def has_hardware_lores(self) -> bool:
        return self._backend == "picamera2" and self.dual_stream

    def _open(self) -> None:
        if self.video_file is not None:
            self._cap = cv2.VideoCapture(str(self.video_file))
            if not self._cap.isOpened():
                raise RuntimeError(f"cannot open video file {self.video_file}")
            self._backend = "file"
            self.width = int(self._cap.get(3)) or self.width
            self.height = int(self._cap.get(4)) or self.height
            logger.info("CameraStream file %s", self.video_file)
            return

        if not self._use_mock and get_platform().on_raspberry_pi:
            try:
                from picamera2 import Picamera2

                self._picam = Picamera2()
                pix_fmt = os.environ.get("CAT_DETERRENT_PIX_FMT", "RGB888").upper()
                controls = _picam_controls(self.fps)
                buffer_count = max(1, CAMERA_BUFFER_COUNT)

                def _configure(with_lores: bool) -> None:
                    assert self._picam is not None
                    kwargs: dict[str, Any] = {
                        "main": {"size": (self.width, self.height), "format": pix_fmt},
                        "controls": controls,
                        "buffer_count": buffer_count,
                    }
                    if with_lores:
                        kwargs["lores"] = {
                            "size": (self.lores_width, self.lores_height),
                            "format": pix_fmt,
                        }
                    config = self._picam.create_video_configuration(**kwargs)
                    self._picam.configure(config)

                try:
                    _configure(with_lores=self.dual_stream)
                except Exception:
                    if self.dual_stream:
                        try:
                            pix_fmt_lores = "YUV420"
                            kwargs = {
                                "main": {"size": (self.width, self.height), "format": "RGB888"},
                                "lores": {
                                    "size": (self.lores_width, self.lores_height),
                                    "format": pix_fmt_lores,
                                },
                                "controls": controls,
                                "buffer_count": buffer_count,
                            }
                            config = self._picam.create_video_configuration(**kwargs)
                            self._picam.configure(config)
                            pix_fmt = "RGB888"
                            self._picam_lores_yuv = True
                        except Exception:
                            self.dual_stream = False
                            pix_fmt = "RGB888"
                            _configure(with_lores=False)
                    else:
                        pix_fmt = "RGB888"
                        _configure(with_lores=False)

                self._picam.start()
                self._backend = "picamera2"
                self._picam_pixel_format = pix_fmt
                logger.info(
                    "CameraStream picamera2 main=%sx%s lores=%s buffer=%s@%sfps",
                    self.width,
                    self.height,
                    f"{self.lores_width}x{self.lores_height}" if self.dual_stream else "off",
                    buffer_count,
                    self.fps,
                )
                return
            except Exception as exc:
                logger.warning(
                    "picamera2 unavailable (%s), falling back to OpenCV. "
                    "CSI camera: sudo apt install python3-picamera2 && "
                    "recreate venv with python3 -m venv .venv --system-site-packages",
                    exc,
                )

        self._cap = cv2.VideoCapture(0)
        if self._cap.isOpened():
            self._cap.set(3, self.width)
            self._cap.set(4, self.height)
            self._backend = "opencv"
            logger.info("CameraStream OpenCV index 0")
        else:
            self._backend = "synthetic"
            logger.warning("no camera; synthetic blank frames")

    def capture_raw(self) -> tuple[bool, np.ndarray, np.ndarray | None]:
        """Grab main BGR and optional lores BGR (for background capture thread)."""
        if self._backend == "picamera2":
            assert self._picam is not None
            try:
                request = self._picam.capture_request()
                try:
                    main = _picam_frame_to_bgr(request.make_array("main"))
                    lores: np.ndarray | None = None
                    if self.dual_stream:
                        lores = _picam_frame_to_bgr(
                            request.make_array("lores"),
                            is_yuv=self._picam_lores_yuv,
                        )
                finally:
                    request.release()
            except Exception:
                main = _picam_frame_to_bgr(self._picam.capture_array("main"))
                lores = None
                if self.dual_stream:
                    lores = _picam_frame_to_bgr(
                        self._picam.capture_array("lores"),
                        is_yuv=self._picam_lores_yuv,
                    )
            return True, main, lores

        if self._backend in ("opencv", "file"):
            assert self._cap is not None
            ok, frame = self._cap.read()
            if not ok and self._backend == "file":
                self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, frame = self._cap.read()
            if not ok:
                blank = np.zeros((self.height, self.width, 3), dtype=np.uint8)
                return False, blank, None
            if frame.shape[1] != self.width or frame.shape[0] != self.height:
                frame = cv2.resize(frame, (self.width, self.height))
            lores = None
            if self.dual_stream:
                lores = cv2.resize(
                    frame, (self.lores_width, self.lores_height), interpolation=cv2.INTER_AREA
                )
            return True, frame, lores

        blank = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        cv2.putText(
            blank,
            "MOCK CAMERA",
            (40, self.height // 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.0,
            (180, 180, 180),
            2,
            cv2.LINE_AA,
        )
        lores = None
        if self.dual_stream:
            lores = cv2.resize(blank, (self.lores_width, self.lores_height))
        return True, blank, lores

    def read(self) -> tuple[bool, np.ndarray]:
        ok, main, _ = self.capture_raw()
        return ok, main

    def close(self) -> None:
        if self._picam is not None:
            self._picam.stop()
            self._picam.close()
            self._picam = None
        if self._cap is not None:
            self._cap.release()
            self._cap = None