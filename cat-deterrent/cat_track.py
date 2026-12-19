#!/usr/bin/env python3
"""Phase 3: detect cat, close the loop on pan/tilt, optional auto pump when locked."""

from __future__ import annotations

from config.bootstrap import ensure_loaded

ensure_loaded()

import argparse
import logging
import os
import signal
import sys
import time
from pathlib import Path

import cv2

from control.closed_loop import ClosedLoopTracker, TrackObservation
from control.config import (
    AIM_DEADBAND,
    AIM_KP_PAN,
    AIM_KP_TILT,
    AIM_LEAD_S,
    AIM_MAX_STEP_DEG,
    AIM_PID_ENABLED,
    COAST_S,
    DECOUPLE_SERVOS,
    LOST_TARGET_S,
    PAN_AIM_INVERT,
    SERVO_HZ,
    SEARCH_DWELL_S,
    SEARCH_MAX_STEP_DEG,
    SEARCH_STEP_DEG,
    SEARCH_PAN_STEPS,
    SEARCH_PATTERN,
    SEARCH_TILT_LEVELS,
    TILT_AIM_INVERT,
    PUMP_AUTO_ENABLED,
    PUMP_COOLDOWN_S,
    PUMP_MIN_CONFIDENCE,
    PUMP_ON_TARGET_HOLD_S,
    PUMP_REQUIRE_TRUSTED,
    TRACK_HOLD_S,
    TRACK_MISS_CYCLES,
)
from control.detection_hold import DetectionHold
from control.servo_worker import ServoControlWorker
from control.track_state import TrackPhase
from control.pump_gate import AutoPumpGate
from hardware.config import PUMP_BURST_DURATION
from hardware.platform import get_platform
from hardware.pump_controller import PumpController
from hardware.servo_controller import ServoController
from vision.async_camera import AsyncCameraStream
from vision.async_detector import AsyncDetector
from vision.bbox_fast_tracker import BboxFastTracker
from vision.bbox_scale import scale_detection
from vision.camera_factory import open_camera_stream
from vision.imx500_camera import Imx500CameraStream
from vision.config import (
    CAMERA_FPS,
    CAMERA_HEIGHT,
    CAMERA_LORES_HEIGHT,
    CAMERA_LORES_WIDTH,
    CAMERA_WIDTH,
    CONTROL_FPS,
    DETECTION_CONFIDENCE,
    DETECTOR_BACKEND,
    IMX500_ENABLED,
    IMX500_MODEL_PATH,
    FAST_TRACK_MODE,
    PREVIEW_FPS,
    ASYNC_DETECT,
    ASYNC_DETECT_HIT_MAX_AGE_S,
    ASYNC_DETECT_MAX_AGE_SEARCH_S,
    ASYNC_DETECT_MAX_AGE_STEADY_S,
    ASYNC_SUBMIT_EVERY_FRAMES,
    TRACK_DETECT_EVERY_N_FRAMES,
    TRACK_DETECT_EVERY_WHILE_TRACKING,
    TRACK_DETECT_SOURCE,
    YOLO_MODEL_NAME,
)
from vision.detector import CatDetector
from vision.preview_web import PreviewWebServer
from vision.types import Detection, pick_best_cat

logger = logging.getLogger(__name__)


def _configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(level=level, format="%(levelname)s %(name)s: %(message)s")


def _draw_overlay(
    frame,
    detections: list[Detection],
    *,
    on_target: bool,
    hold_active: bool = False,
    track_tag: str = "",
    splashing: bool = False,
) -> None:
    h, w = frame.shape[:2]
    cx, cy = w // 2, h // 2
    cv2.line(frame, (cx - 20, cy), (cx + 20, cy), (200, 200, 0), 1)
    cv2.line(frame, (cx, cy - 20), (cx, cy + 20), (200, 200, 0), 1)
    if on_target:
        cv2.circle(frame, (cx, cy), 14, (0, 255, 255), 2)
    tag = "SPLASH" if splashing else (track_tag or ("HOLD" if hold_active else ""))
    if tag:
        cv2.putText(
            frame,
            tag,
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
        description="Closed-loop cat tracking (pan/tilt) with optional auto pump"
    )
    parser.add_argument("--mock", action="store_true", help="Mock camera/detector/servos")
    parser.add_argument("--video-file", type=Path, help="Video file instead of live camera")
    parser.add_argument(
        "--dry-servos",
        action="store_true",
        help="Log pan/tilt commands without writing servos",
    )
    parser.add_argument(
        "--fire",
        action="store_true",
        help="Enable auto pump when locked on target (or CAT_DETERRENT_PUMP_AUTO=1)",
    )
    parser.add_argument(
        "--dry-pump",
        action="store_true",
        help="Log pump bursts without energizing relay",
    )
    parser.add_argument(
        "--no-search",
        action="store_true",
        help="Hold position when no cat (disable pan/tilt search sweep)",
    )
    parser.add_argument(
        "--sync-camera",
        action="store_true",
        help="Synchronous capture (default for imx500)",
    )
    parser.add_argument(
        "--async-camera",
        action="store_true",
        help="Background capture thread (can desync imx500 boxes while scanning)",
    )
    parser.add_argument(
        "--sync-detect",
        action="store_true",
        help="Run YOLO on the control thread (debug; disables async_detect)",
    )
    parser.add_argument(
        "--sync-control",
        action="store_true",
        help="Run servos on the camera thread (disables %g Hz servo worker)"
        % SERVO_HZ,
    )
    parser.add_argument("--conf", type=float, default=DETECTION_CONFIDENCE)
    parser.add_argument(
        "--detector",
        choices=("auto", "opencv", "yolo", "imx500"),
        default=DETECTOR_BACKEND
        if DETECTOR_BACKEND in ("auto", "opencv", "yolo", "imx500")
        else "auto",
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
    parser.add_argument(
        "--preview-fps",
        type=int,
        default=PREVIEW_FPS,
        help="MJPEG preview rate (control loop can run faster)",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser.parse_args(argv)


def _servo_mock(args: argparse.Namespace) -> bool | None:
    if args.mock:
        return True
    if os.environ.get("CAT_DETERRENT_MOCK_SERVOS", "").lower() in ("1", "true", "yes"):
        return True
    return None


def _pump_mock(args: argparse.Namespace) -> bool | None:
    if args.mock:
        return True
    if os.environ.get("CAT_DETERRENT_MOCK_PUMP", "").lower() in ("1", "true", "yes"):
        return True
    return _servo_mock(args)


def _scale_lores_detections(
    detections: list[Detection], *, lores_w: int, lores_h: int, main_w: int, main_h: int
) -> list[Detection]:
    return [
        scale_detection(
            d,
            from_width=lores_w,
            from_height=lores_h,
            to_width=main_w,
            to_height=main_h,
        )
        for d in detections
    ]


def _accept_async_snap(snap, age_s: float, *, searching: bool) -> bool:
    if snap.detections and age_s <= ASYNC_DETECT_HIT_MAX_AGE_S:
        return True
    limit = ASYNC_DETECT_MAX_AGE_SEARCH_S if searching else ASYNC_DETECT_MAX_AGE_STEADY_S
    return age_s <= limit


def _inference_frame(
    frame_bgr,
    *,
    detect_source: str,
    read_detect_frame,
    lores_w: int,
    lores_h: int,
):
    if detect_source == "main_resize":
        if frame_bgr.shape[1] == lores_w and frame_bgr.shape[0] == lores_h:
            return frame_bgr
        return cv2.resize(frame_bgr, (lores_w, lores_h), interpolation=cv2.INTER_AREA)
    _, lores = read_detect_frame()
    return lores


def _resolve_aim_detection(
    *,
    frame_bgr,
    frame_w: int,
    frame_h: int,
    ran_inference: bool,
    detector: CatDetector,
    fast: BboxFastTracker,
    read_detect_frame,
    detect_source: str,
    lores_w: int,
    lores_h: int,
    async_overlay: list[Detection] | None = None,
    init_frame_bgr=None,
) -> tuple[Detection | None, Detection | None, list[Detection]]:
    """Returns (aim_detection, yolo_best_on_main, scaled_yolo_list_for_overlay)."""
    yolo_best: Detection | None = None
    overlay: list[Detection] = []

    if ran_inference:
        if async_overlay is not None:
            overlay = async_overlay
        else:
            infer_bgr = _inference_frame(
                frame_bgr,
                detect_source=detect_source,
                read_detect_frame=read_detect_frame,
                lores_w=lores_w,
                lores_h=lores_h,
            )
            raw = detector.detect(infer_bgr)
            overlay = _scale_lores_detections(
                raw, lores_w=lores_w, lores_h=lores_h, main_w=frame_w, main_h=frame_h
            )
        yolo_best = pick_best_cat(overlay)
        track_frame = init_frame_bgr if init_frame_bgr is not None else frame_bgr
        if yolo_best is not None:
            if fast.enabled:
                fast.init_from_detection(track_frame, yolo_best)
            return yolo_best, yolo_best, overlay
        if fast.enabled:
            fast.reset()
        return None, None, overlay

    if fast.enabled:
        tracked = fast.update(frame_bgr, frame_width=frame_w, frame_height=frame_h)
        if tracked is not None:
            return tracked, yolo_best, overlay
        if ran_inference:
            fast.reset()
        return None, yolo_best, overlay

    if ran_inference:
        return yolo_best, yolo_best, overlay
    return None, None, overlay


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv or sys.argv[1:])
    _configure_logging(args.verbose)

    platform = get_platform()
    if platform.on_raspberry_pi:
        print(f"Board: {platform.board_model}  profile={platform.profile.value}")

    control_fps = CONTROL_FPS
    control_period = 1.0 / max(1, control_fps)
    preview_period = 1.0 / max(1, args.preview_fps)
    decouple_servos = DECOUPLE_SERVOS and not args.sync_control

    aim_mode = "PID+lead" if AIM_PID_ENABLED else "P"
    print(
        f"aim: {aim_mode} Kp pan={AIM_KP_PAN} tilt={AIM_KP_TILT} "
        f"max_step={AIM_MAX_STEP_DEG}° deadband={AIM_DEADBAND} lead={AIM_LEAD_S}s "
        f"invert pan={PAN_AIM_INVERT} tilt={TILT_AIM_INVERT}"
    )
    use_imx500 = IMX500_ENABLED and not args.mock
    async_note = ""
    use_async = (
        ASYNC_DETECT
        and not use_imx500
        and not args.mock
        and not args.sync_detect
        and not args.no_search
    )
    if args.no_search and ASYNC_DETECT and not args.mock and not args.sync_detect:
        print("note: --no-search uses sync detect (async empty results break lock-on)")
    if use_async:
        async_note = (
            f"async detect + sync every {TRACK_DETECT_EVERY_N_FRAMES} frame(s) while SEARCH; "
            f"hit<={ASYNC_DETECT_HIT_MAX_AGE_S}s submit/={ASYNC_SUBMIT_EVERY_FRAMES}"
        )
    elif use_imx500:
        async_note = "imx500 on-sensor infer every frame"
    else:
        async_note = f"detect every {TRACK_DETECT_EVERY_N_FRAMES} frame(s)"
    if use_imx500:
        print(f"imx500: model={IMX500_MODEL_PATH}")
    print(
        f"latency: {async_note}, "
        f"source={TRACK_DETECT_SOURCE} @ {CAMERA_LORES_WIDTH}x{CAMERA_LORES_HEIGHT}, "
        f"fast_track={FAST_TRACK_MODE}, capture thread uncapped, "
        f"servo {SERVO_HZ:.0f} Hz ({'decoupled' if decouple_servos else f'sync {control_fps} FPS'}), "
        f"preview {args.preview_fps} FPS"
    )
    print(
        f"track FSM: TRACKING → COASTING {COAST_S:.2f}s → SEARCHING "
        f"(hold {TRACK_HOLD_S:.2f}s / {TRACK_MISS_CYCLES} misses, idle {LOST_TARGET_S:.2f}s)"
    )
    if not args.no_search:
        pat = SEARCH_PATTERN.strip().lower()
        if pat in ("coverage", "raster", "koopman", "smooth"):
            print(
                f"search: {SEARCH_PATTERN} continuous, slew {SEARCH_STEP_DEG:.1f}°/frame "
                f"(slower at pan center)"
            )
        else:
            print(
                f"search: {SEARCH_PATTERN} slew {SEARCH_MAX_STEP_DEG}°/frame, dwell {SEARCH_DWELL_S}s, "
                f"{SEARCH_TILT_LEVELS} tilt level(s), {SEARCH_PAN_STEPS} pan step(s)"
            )
    print(
        "If servos move away from the cat, flip pan_invert / tilt_invert in cat_deterrent.ini [aim]"
    )
    pump_auto = args.fire or PUMP_AUTO_ENABLED
    if pump_auto:
        print(
            f"pump: auto ON burst={PUMP_BURST_DURATION}s cooldown={PUMP_COOLDOWN_S}s "
            f"lock_hold={PUMP_ON_TARGET_HOLD_S}s min_conf={PUMP_MIN_CONFIDENCE} "
            f"require_yolo={PUMP_REQUIRE_TRUSTED}"
            + (" (dry-pump)" if args.dry_pump else "")
        )
    else:
        print("pump: off (use --fire or CAT_DETERRENT_PUMP_AUTO=1; test with manual_control.py)")
    print("Tune servo limits in hardware/config.py; test mech with manual_control.py first.")
    print("Ctrl+C to stop.")

    base_cam = open_camera_stream(
        width=args.width,
        height=args.height,
        fps=args.fps,
        mock=args.mock,
        video_file=args.video_file,
        dual_stream=not use_imx500,
    )
    camera: AsyncCameraStream | Imx500CameraStream = base_cam
    imx_sync_cam = use_imx500 and not args.async_camera
    use_sync_camera = args.sync_camera or imx_sync_cam
    if not use_sync_camera:
        camera = AsyncCameraStream(base_cam)
    elif imx_sync_cam:
        print("imx500: sync capture (frame + boxes stay aligned while scanning)")

    def read_detect_frame() -> tuple[bool, object]:
        if isinstance(camera, AsyncCameraStream):
            return camera.read_detect_frame()
        frame = camera.read()[1]
        lores = cv2.resize(
            frame,
            (base_cam.lores_width, base_cam.lores_height),
            interpolation=cv2.INTER_AREA,
        )
        return True, lores

    def read_main() -> tuple[bool, object, float, list[Detection] | None]:
        if isinstance(camera, AsyncCameraStream):
            if use_imx500:
                ok, frame, ts, dets = camera.read_latest_with_detections()
                return ok, frame, ts, dets
            ok, frame, ts = camera.read_latest()
            return ok, frame, ts, None
        if isinstance(base_cam, Imx500CameraStream):
            ok, frame = base_cam.read()
            return ok, frame, time.monotonic(), base_cam.pop_detections()
        ok, frame = base_cam.read()
        return ok, frame, time.monotonic(), None

    lores_w = base_cam.lores_width
    lores_h = base_cam.lores_height
    frame_w = base_cam.width
    frame_h = base_cam.height

    detector = CatDetector(
        mock=args.mock,
        confidence=args.conf,
        model_name=args.model,
        backend=args.detector,
    )
    if not args.mock:
        print(f"detector backend: {detector.backend}")

    async_det: AsyncDetector | None = None
    if use_async:
        async_det = AsyncDetector(detector, main_width=frame_w, main_height=frame_h)

    fast = BboxFastTracker()
    servos = ServoController(mock=_servo_mock(args))
    tracker = ClosedLoopTracker(
        servos,
        dry_run=args.dry_servos,
        search_enabled=False if args.no_search else None,
    )
    pump_gate: AutoPumpGate | None = None
    if pump_auto:
        pump = PumpController(mock=_pump_mock(args))
        pump_gate = AutoPumpGate(
            pump,
            enabled=True,
            burst_s=PUMP_BURST_DURATION,
            cooldown_s=PUMP_COOLDOWN_S,
            min_confidence=PUMP_MIN_CONFIDENCE,
            require_trusted=PUMP_REQUIRE_TRUSTED,
            on_target_hold_s=PUMP_ON_TARGET_HOLD_S,
            dry_run=args.dry_pump,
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

    for _ in range(100):
        ok, _, _, _ = read_main()
        if ok:
            break
        time.sleep(0.02)

    frame_index = 0
    main_ring: dict[int, object] = {}
    det_hold = DetectionHold(hold_s=TRACK_HOLD_S, miss_cycles=TRACK_MISS_CYCLES)
    hold_active = False
    yolo_confirmed_cat = False
    last_preview_ts = 0.0
    log_every = TRACK_DETECT_EVERY_N_FRAMES * 5
    prev_searching = False
    had_target_last_loop = False
    stale_cat_drop_count = 0
    pump_sidecar: dict[str, object] = {
        "best": None,
        "pump_trusted": False,
    }

    def _servo_aux_tick(now: float) -> None:
        if pump_gate is None:
            return
        best_det = pump_sidecar["best"]
        pump_gate.tick(
            now,
            on_target=tracker.on_target,
            has_cat=best_det is not None,
            searching=tracker.searching,
            trusted=bool(pump_sidecar["pump_trusted"]),
            confidence=best_det.confidence if best_det is not None else 0.0,
        )

    servo_worker: ServoControlWorker | None = None
    if decouple_servos:
        servo_worker = ServoControlWorker(
            tracker,
            hz=SERVO_HZ,
            on_tick=_servo_aux_tick,
        )
        servo_worker.start()

    try:
        while running:
            loop_start = time.monotonic()
            ok, frame, _frame_ts, sensor_dets = read_main()
            if not ok:
                time.sleep(0.02)
                continue

            async_overlay: list[Detection] | None = None
            init_frame = None
            ran_inference = False
            detect_every = (
                TRACK_DETECT_EVERY_WHILE_TRACKING
                if had_target_last_loop
                else TRACK_DETECT_EVERY_N_FRAMES
            )
            if use_imx500:
                ran_inference = True
                async_overlay = sensor_dets if sensor_dets is not None else []
                init_frame = frame
            elif async_det is not None:
                if frame_index % ASYNC_SUBMIT_EVERY_FRAMES == 0:
                    main_ring[frame_index] = frame.copy()
                    for old_id in list(main_ring):
                        if frame_index - old_id > 24:
                            del main_ring[old_id]
                    async_det.submit(
                        _inference_frame(
                            frame,
                            detect_source=TRACK_DETECT_SOURCE,
                            read_detect_frame=read_detect_frame,
                            lores_w=lores_w,
                            lores_h=lores_h,
                        ),
                        frame_id=frame_index,
                        captured_mono=loop_start,
                    )
                snap = async_det.poll()
                if snap is not None:
                    age_s = time.monotonic() - snap.captured_mono
                    if _accept_async_snap(snap, age_s, searching=prev_searching):
                        # Empty async infer clears fast track — only while SEARCH runs.
                        # While locked on a cat (not searching), ignore empty async.
                        if snap.detections or prev_searching:
                            ran_inference = True
                            async_overlay = snap.detections
                            init_frame = main_ring.get(snap.frame_id)
                    else:
                        if snap.detections:
                            stale_cat_drop_count += 1
                            if stale_cat_drop_count <= 3 or stale_cat_drop_count % 20 == 0:
                                logger.info(
                                    "dropped stale cat hit age=%.2fs frame_id=%d "
                                    "(search=%s)",
                                    age_s,
                                    snap.frame_id,
                                    prev_searching,
                                )
                # Sync on live frame while scanning or chasing a moving cat.
                if frame_index % detect_every == 0 and (prev_searching or had_target_last_loop):
                    ran_inference = True
                    async_overlay = None
                    init_frame = frame
            else:
                ran_inference = frame_index % detect_every == 0
            aim_raw, yolo_best, yolo_overlay = _resolve_aim_detection(
                frame_bgr=frame,
                frame_w=frame_w,
                frame_h=frame_h,
                ran_inference=ran_inference,
                detector=detector,
                fast=fast,
                read_detect_frame=read_detect_frame,
                detect_source=TRACK_DETECT_SOURCE,
                lores_w=lores_w,
                lores_h=lores_h,
                async_overlay=async_overlay,
                init_frame_bgr=init_frame,
            )

            now = time.monotonic()
            if ran_inference and yolo_best is not None:
                yolo_confirmed_cat = True
            if aim_raw is None:
                yolo_confirmed_cat = False

            aim_trusted = aim_raw is not None and (
                (use_imx500 and ran_inference)
                or (fast.enabled and fast.last_source == "yolo")
                or (not fast.enabled and ran_inference)
            )
            pump_trusted = (not PUMP_REQUIRE_TRUSTED) or yolo_confirmed_cat
            held = det_hold.resolve(
                aim_raw,
                now=now,
                ran_inference=ran_inference,
                trusted=aim_trusted,
            )
            best = held.detection if held is not None else None
            hold_active = held is not None and not held.fresh

            pump_sidecar["best"] = best
            pump_sidecar["pump_trusted"] = pump_trusted
            tracker.publish(
                TrackObservation(
                    best,
                    frame_w,
                    frame_h,
                    captured_mono=now,
                )
            )
            if not decouple_servos:
                tracker.tick(now=now)
                _servo_aux_tick(now)
            prev_searching = tracker.searching
            had_target_last_loop = best is not None

            if best is not None:
                overlay_dets = [best]
            else:
                overlay_dets = yolo_overlay

            track_tag = ""
            phase = tracker.phase
            if hold_active and phase == TrackPhase.TRACKING:
                track_tag = "HOLD"
            elif tracker.recenter_active:
                track_tag = "RECENTER"
            elif phase == TrackPhase.COASTING:
                track_tag = "COAST"
            elif fast.enabled and fast.last_source in ("flow", "mosse"):
                track_tag = fast.last_source.upper()
            elif phase != TrackPhase.TRACKING:
                track_tag = phase.value.upper()

            if frame_index % log_every == 0:
                if best is not None:
                    status = "LOCKED" if tracker.on_target else "tracking"
                    if pump_gate is not None and pump_gate.splashing:
                        status = "SPLASH"
                    suffix = f" [{track_tag}]" if track_tag else ""
                    print(
                        f"{status}{suffix} pan={servos.pan:.0f}° tilt={servos.tilt:.0f}° "
                        f"conf={best.confidence:.2f}"
                    )
                elif phase == TrackPhase.SEARCHING:
                    print(f"SEARCH pan={servos.pan:.0f}° tilt={servos.tilt:.0f}°")
                elif phase == TrackPhase.COASTING:
                    print(f"COAST pan={servos.pan:.0f}° tilt={servos.tilt:.0f}°")

            want_preview = use_gui or web_preview is not None
            if want_preview and (now - last_preview_ts) >= preview_period:
                last_preview_ts = now
                vis = frame.copy()
                _draw_overlay(
                    vis,
                    overlay_dets,
                    on_target=tracker.on_target,
                    hold_active=hold_active,
                    track_tag=track_tag,
                    splashing=pump_gate is not None and pump_gate.splashing,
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
            if not decouple_servos:
                elapsed = time.monotonic() - loop_start
                sleep_s = control_period - elapsed
                if sleep_s > 0:
                    time.sleep(sleep_s)
    finally:
        if servo_worker is not None:
            servo_worker.stop()
        if async_det is not None:
            async_det.close()
        if pump_gate is not None:
            pump_gate.close()
        tracker.close()
        if isinstance(camera, AsyncCameraStream):
            camera.close()
        else:
            base_cam.close()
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