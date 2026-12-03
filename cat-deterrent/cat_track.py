#!/usr/bin/env python3
"""Phase 3: detect cat and close the loop on pan/tilt (no auto pump in v1)."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import time
from pathlib import Path

import cv2

from control.closed_loop import ClosedLoopTracker
from control.config import (
    AIM_DEADBAND,
    AIM_KP_PAN,
    AIM_KP_TILT,
    AIM_MAX_STEP_DEG,
    LOST_TARGET_S,
    PAN_AIM_INVERT,
    SEARCH_INTERVAL_S,
    SEARCH_PAN_STEPS,
    SEARCH_TILT_LEVELS,
    TILT_AIM_INVERT,
    TRACK_HOLD_S,
    TRACK_MISS_CYCLES,
)
from control.detection_hold import DetectionHold
from hardware.platform import get_platform
from hardware.servo_controller import ServoController
from vision.camera import CameraStream
from vision.config import (
    CAMERA_FPS,
    CAMERA_HEIGHT,
    CAMERA_WIDTH,
    DETECT_EVERY_N_FRAMES,
    DETECTION_CONFIDENCE,
    DETECTOR_BACKEND,
    YOLO_MODEL_NAME,
)
from vision.detector import CatDetector
from vision.preview_web import PreviewWebServer
from vision.types import Detection, pick_best_cat


def _configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(level=level, format="%(levelname)s %(name)s: %(message)s")


def _draw_overlay(
    frame,
    detections: list[Detection],
    *,
    on_target: bool,
    hold_active: bool = False,
) -> None:
    h, w = frame.shape[:2]
    cx, cy = w // 2, h // 2
    cv2.line(frame, (cx - 20, cy), (cx + 20, cy), (200, 200, 0), 1)
    cv2.line(frame, (cx, cy - 20), (cx, cy + 20), (200, 200, 0), 1)
    if on_target:
        cv2.circle(frame, (cx, cy), 14, (0, 255, 255), 2)
    if hold_active:
        cv2.putText(
            frame,
            "HOLD",
            (8, h - 12),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 180, 255),
            1,
            cv2.LINE_AA,
        )

    for det in detections:
        cv2.rectangle(frame, (det.x1, det.y1), (det.x2, det.y2), (0, 200, 80), 2)
        label = f"{det.label} {det.confidence:.2f}"
        cv2.putText(
            frame,
            label,
            (det.x1, max(det.y1 - 8, 12)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 200, 80),
            1,
            cv2.LINE_AA,
        )


def _opencv_gui_available() -> bool:
    try:
        cv2.namedWindow("__cat_track_test", cv2.WINDOW_AUTOSIZE)
        cv2.destroyWindow("__cat_track_test")
        return True
    except cv2.error:
        return False


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Closed-loop cat tracking (pan/tilt); pump not used in v1"
    )
    parser.add_argument("--mock", action="store_true", help="Mock camera/detector/servos")
    parser.add_argument("--video-file", type=Path, help="Video file instead of live camera")
    parser.add_argument(
        "--dry-servos",
        action="store_true",
        help="Log pan/tilt commands without writing servos",
    )
    parser.add_argument(
        "--no-search",
        action="store_true",
        help="Hold position when no cat (disable pan/tilt search sweep)",
    )
    parser.add_argument("--conf", type=float, default=DETECTION_CONFIDENCE)
    parser.add_argument(
        "--detector",
        choices=("auto", "opencv", "yolo"),
        default=DETECTOR_BACKEND if DETECTOR_BACKEND in ("auto", "opencv", "yolo") else "auto",
    )
    parser.add_argument("--model", default=YOLO_MODEL_NAME)
    parser.add_argument("--width", type=int, default=CAMERA_WIDTH)
    parser.add_argument("--height", type=int, default=CAMERA_HEIGHT)
    parser.add_argument("--fps", type=int, default=CAMERA_FPS)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument(
        "--preview-web",
        nargs="?",
        const=8765,
        type=int,
        metavar="PORT",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser.parse_args(argv)


def _servo_mock(args: argparse.Namespace) -> bool | None:
    if args.mock:
        return True
    if os.environ.get("CAT_DETERRENT_MOCK_SERVOS", "").lower() in ("1", "true", "yes"):
        return True
    return None


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv or sys.argv[1:])
    _configure_logging(args.verbose)

    platform = get_platform()
    if platform.on_raspberry_pi:
        print(f"Board: {platform.board_model}  profile={platform.profile.value}")

    print(
        f"aim: Kp pan={AIM_KP_PAN} tilt={AIM_KP_TILT} "
        f"max_step={AIM_MAX_STEP_DEG}° deadband={AIM_DEADBAND} "
        f"invert pan={PAN_AIM_INVERT} tilt={TILT_AIM_INVERT}"
    )
    if not args.no_search:
        print(
            f"search: every {SEARCH_INTERVAL_S}s, "
            f"{SEARCH_TILT_LEVELS} tilt level(s), {SEARCH_PAN_STEPS} pan step(s); "
            f"pause {LOST_TARGET_S}s after last cat"
        )
    print(
        f"track hold: {TRACK_HOLD_S:.2f}s, {TRACK_MISS_CYCLES} empty inference cycle(s) to drop"
    )
    print("Tune servo limits in hardware/config.py; test mech with manual_control.py first.")
    print("Pump is disabled in v1 (future: fire when on_target). Ctrl+C to stop.")

    camera = CameraStream(
        width=args.width,
        height=args.height,
        fps=args.fps,
        mock=args.mock,
        video_file=args.video_file,
    )
    detector = CatDetector(
        mock=args.mock,
        confidence=args.conf,
        model_name=args.model,
        backend=args.detector,
    )
    if not args.mock:
        print(f"detector backend: {detector.backend}")

    servos = ServoController(mock=_servo_mock(args))
    tracker = ClosedLoopTracker(
        servos,
        dry_run=args.dry_servos,
        search_enabled=False if args.no_search else None,
    )
    print(f"pan={servos.pan:.0f}° tilt={servos.tilt:.0f}°")

    running = True

    def on_signal(_sig: int, _frame: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, on_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, on_signal)

    use_gui = args.preview
    if use_gui and not _opencv_gui_available():
        print("OpenCV GUI unavailable; use --preview-web")
        use_gui = False

    web_preview: PreviewWebServer | None = None
    if args.preview_web is not None:
        port = args.preview_web if args.preview_web > 0 else 8765
        web_preview = PreviewWebServer(port=port)
        web_preview.start()
        print(f"Browser preview: http://<pi-ip>:{port}/")

    frame_index = 0
    last_detections: list[Detection] = []
    det_hold = DetectionHold(hold_s=TRACK_HOLD_S, miss_cycles=TRACK_MISS_CYCLES)
    hold_active = False

    try:
        while running:
            ok, frame = camera.read()
            if not ok:
                time.sleep(0.05)
                continue

            ran_inference = frame_index % DETECT_EVERY_N_FRAMES == 0
            if ran_inference:
                last_detections = detector.detect(frame)

            raw_best = pick_best_cat(last_detections)
            now = time.monotonic()
            held = det_hold.resolve(raw_best, now=now, ran_inference=ran_inference)
            best = held.detection if held is not None else None
            hold_active = held is not None and not held.fresh

            tracker.update(best, camera.width, camera.height)

            overlay_dets = last_detections
            if hold_active and best is not None and raw_best is None:
                overlay_dets = [best]

            if frame_index % (DETECT_EVERY_N_FRAMES * 5) == 0:
                if best is not None:
                    status = "LOCKED" if tracker.on_target else "tracking"
                    if hold_active:
                        status = f"{status} (hold)"
                    print(
                        f"{status} pan={servos.pan:.0f}° tilt={servos.tilt:.0f}° "
                        f"conf={best.confidence:.2f}"
                    )
                elif tracker.searching:
                    print(f"SEARCH pan={servos.pan:.0f}° tilt={servos.tilt:.0f}°")

            if use_gui or web_preview is not None:
                vis = frame.copy()
                _draw_overlay(
                    vis,
                    overlay_dets,
                    on_target=tracker.on_target,
                    hold_active=hold_active,
                )
                if web_preview is not None:
                    ok_jpg, buf = cv2.imencode(".jpg", vis, [cv2.IMWRITE_JPEG_QUALITY, 80])
                    if ok_jpg:
                        web_preview.publish_jpeg(buf.tobytes())
                if use_gui:
                    cv2.imshow("cat_track", vis)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        running = False

            frame_index += 1
            time.sleep(max(0.0, 1.0 / args.fps - 0.001))
    finally:
        tracker.close()
        camera.close()
        if web_preview is not None:
            web_preview.stop()
        if use_gui:
            try:
                cv2.destroyAllWindows()
            except cv2.error:
                pass

    return 0


if __name__ == "__main__":
    raise SystemExit(main())