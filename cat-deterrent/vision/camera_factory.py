"""Open the right camera backend for the current rig."""

from __future__ import annotations

from pathlib import Path
from typing import Union

from vision.camera import CameraStream
from vision.config import CAMERA_KIND, IMX500_ENABLED
from vision.imx500_camera import Imx500CameraStream

CameraHandle = Union[CameraStream, Imx500CameraStream]


def open_camera_stream(
    *,
    width: int,
    height: int,
    fps: int,
    mock: bool | None,
    video_file: Path | None,
    dual_stream: bool = True,
) -> CameraHandle:
    kind = CAMERA_KIND.strip().lower()
    if kind in ("auto", ""):
        kind = "imx500" if IMX500_ENABLED else "standard"
    if kind == "imx500":
        return Imx500CameraStream(
            width=width,
            height=height,
            fps=fps,
            mock=mock,
            video_file=video_file,
        )
    return CameraStream(
        width=width,
        height=height,
        fps=fps,
        mock=mock,
        video_file=video_file,
        dual_stream=dual_stream,
    )