"""Picamera2 + IMX500 AI Camera — inference runs on the sensor."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from hardware.platform import get_platform, should_use_mock
from vision.camera import _picam_controls, _picam_frame_to_bgr
from vision.config import (
    CAMERA_BUFFER_COUNT,
    CAMERA_FPS,
    CAMERA_HEIGHT,
    CAMERA_WIDTH,
    DETECTION_CONFIDENCE,
    IMX500_BBOX_NORMALIZATION,
    IMX500_BBOX_ORDER,
    IMX500_MODEL_PATH,
    IMX500_POSTPROCESS,
    IMX500_PRESERVE_ASPECT,
)
from vision.imx500_models import model_parse_hints, resolve_imx500_model
from vision.imx500_parse import (
    Imx500ParseOptions,
    _cat_class_indices,
    imx500_available,
    parse_imx500_metadata,
)
from vision.types import Detection

logger = logging.getLogger(__name__)

class Imx500CameraStream:
    """Main BGR stream with per-frame cat detections from the IMX500 NPU."""

    def __init__(
        self,
        width: int = CAMERA_WIDTH,
        height: int = CAMERA_HEIGHT,
        fps: int = CAMERA_FPS,
        mock: bool | None = None,
        video_file: Path | None = None,
        *,
        model_path: Path | None = None,
    ) -> None:
        self.width = width
        self.height = height
        self.fps = fps
        self.video_file = video_file
        self.dual_stream = False
        self.lores_width = width
        self.lores_height = height
        self._use_mock = should_use_mock(mock) or video_file is not None
        self._backend = "none"
        self._picam: Any = None
        self._imx500: Any = None
        self._parse_opts: Imx500ParseOptions | None = None
        self._last_detections: list[Detection] = []
        self._open(model_path)

    @property
    def uses_on_camera_inference(self) -> bool:
        return self._backend == "imx500"

    def _resolve_model(self, model_path: Path | None) -> Path:
        if model_path is not None and model_path.is_file():
            return model_path
        configured = str(model_path) if model_path is not None else IMX500_MODEL_PATH
        return resolve_imx500_model(configured)

    def _open(self, model_path: Path | None) -> None:
        if self.video_file is not None or self._use_mock or not get_platform().on_raspberry_pi:
            self._backend = "synthetic"
            logger.warning("Imx500CameraStream mock/synthetic (no AI camera)")
            return

        if not imx500_available():
            raise RuntimeError(
                "IMX500 picamera2 support missing. On the Pi run: "
                "sudo apt install imx500-all python3-picamera2 python3-opencv python3-munkres"
            )

        from picamera2 import Picamera2
        from picamera2.devices import IMX500
        from picamera2.devices.imx500 import NetworkIntrinsics

        rpk = self._resolve_model(model_path)
        logger.info("imx500 model file: %s", rpk)

        self._imx500 = IMX500(str(rpk))
        intrinsics = self._imx500.network_intrinsics
        if intrinsics is None:
            intrinsics = NetworkIntrinsics()
            intrinsics.task = "object detection"
        elif getattr(intrinsics, "task", "") != "object detection":
            raise RuntimeError(f"IMX500 model is not object detection (task={intrinsics.task!r})")

        hints = model_parse_hints(rpk)
        if IMX500_BBOX_NORMALIZATION is not None:
            intrinsics.bbox_normalization = IMX500_BBOX_NORMALIZATION
        elif hints.get("bbox_normalization") is not None:
            intrinsics.bbox_normalization = bool(hints["bbox_normalization"])
        if IMX500_BBOX_ORDER:
            intrinsics.bbox_order = IMX500_BBOX_ORDER
        elif hints.get("bbox_order"):
            intrinsics.bbox_order = str(hints["bbox_order"])
        postprocess = IMX500_POSTPROCESS
        if not postprocess and hints.get("postprocess"):
            postprocess = str(hints["postprocess"])
        if not postprocess and "nanodet" in rpk.name.lower():
            postprocess = "nanodet"
        if postprocess in ("", "nanodet"):
            intrinsics.postprocess = postprocess or ""
        intrinsics.preserve_aspect_ratio = IMX500_PRESERVE_ASPECT
        if getattr(intrinsics, "ignore_dash_labels", None) is not False:
            intrinsics.ignore_dash_labels = True

        # Keep the full label table — class ids from the NPU index into this list.
        labels = list(intrinsics.labels or [])

        self._parse_opts = Imx500ParseOptions(
            bbox_normalization=bool(getattr(intrinsics, "bbox_normalization", False)),
            bbox_order=str(getattr(intrinsics, "bbox_order", "yx")),
            postprocess=str(getattr(intrinsics, "postprocess", "") or ""),
            labels=labels or None,
        )
        if labels:
            cat_ids = sorted(_cat_class_indices(labels, 15))
            logger.info(
                "imx500 labels=%d cat class index(es)=%s (bbox_order=%s norm=%s)",
                len(labels),
                cat_ids,
                self._parse_opts.bbox_order,
                self._parse_opts.bbox_normalization,
            )

        if hasattr(self._imx500, "show_network_fw_progress_bar"):
            self._imx500.show_network_fw_progress_bar()

        self._picam = Picamera2(self._imx500.camera_num)
        controls = _picam_controls(self.fps)
        buffer_count = max(1, CAMERA_BUFFER_COUNT)
        pix_fmt = os.environ.get("CAT_DETERRENT_PIX_FMT", "RGB888").upper()
        config = self._picam.create_preview_configuration(
            main={"size": (self.width, self.height), "format": pix_fmt},
            controls=controls,
            buffer_count=max(buffer_count, 4),
        )
        self._picam.configure(config)
        self._picam.start()
        if IMX500_PRESERVE_ASPECT and hasattr(self._imx500, "set_auto_aspect_ratio"):
            self._imx500.set_auto_aspect_ratio()
        self._backend = "imx500"
        logger.info(
            "Imx500CameraStream model=%s main=%sx%s@%sfps buffer=%s",
            rpk.name,
            self.width,
            self.height,
            self.fps,
            buffer_count,
        )

    def pop_detections(self) -> list[Detection]:
        """Detections paired with the last capture_raw() / read()."""
        return self._last_detections

    def capture_raw(self) -> tuple[bool, np.ndarray, np.ndarray | None]:
        if self._backend == "imx500":
            assert self._picam is not None and self._imx500 is not None
            assert self._parse_opts is not None
            request = self._picam.capture_request()
            try:
                metadata = request.get_metadata()
                main = _picam_frame_to_bgr(request.make_array("main"))
                self._parse_opts.threshold = DETECTION_CONFIDENCE
                self._last_detections = parse_imx500_metadata(
                    self._imx500,
                    self._picam,
                    metadata,
                    self._parse_opts,
                )
            finally:
                request.release()
            return True, main, None

        blank = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        cv2.putText(
            blank,
            "IMX500 MOCK",
            (40, self.height // 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.0,
            (180, 180, 180),
            2,
            cv2.LINE_AA,
        )
        self._last_detections = []
        return True, blank, None

    def read(self) -> tuple[bool, np.ndarray]:
        ok, main, _ = self.capture_raw()
        return ok, main

    def close(self) -> None:
        if self._picam is not None:
            self._picam.stop()
            self._picam.close()
            self._picam = None
        self._imx500 = None