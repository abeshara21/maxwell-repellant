"""Closed-loop tracker: detection in frame → pan/tilt servos."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

from control.aim_mapper import AimError, AimPidState, aim_step, error_from_detection
from control.config import (
    COAST_GAIN,
    COAST_S,
    LOST_TARGET_S,
    SEARCH_ARRIVE_DEG,
    SEARCH_COVERAGE_HFOV,
    SEARCH_COVERAGE_OVERLAP,
    SEARCH_COVERAGE_VFOV,
    SEARCH_DWELL_S,
    SEARCH_ENABLED,
    SEARCH_PAN_STEPS,
    SEARCH_PATTERN,
    SEARCH_RECENTER_S,
    SEARCH_SQUARE_FIRST_HALF,
    SEARCH_STEP_DEG,
    SEARCH_TILT_ANGLES,
    SEARCH_TILT_LEVELS,
)
from control.search_coverage import CoverageSearch
from control.search_pattern import (
    PanTiltSearch,
    build_search_waypoints_for_pattern,
    parse_tilt_angles,
    slew_toward,
)
from control.track_state import TrackPhase
from hardware.config import PAN_MAX, PAN_MIN, TILT_MAX, TILT_MIN
from hardware.servo_controller import ServoController
from vision.types import Detection

logger = logging.getLogger(__name__)


@dataclass
class TrackObservation:
    """Latest vision result for the control loop (may be stale vs capture thread)."""

    detection: Detection | None
    frame_width: int
    frame_height: int
    captured_mono: float = 0.0


class ClosedLoopTracker:
    """
    TRACKING → COASTING → SEARCHING state machine.

    Camera thread calls :meth:`publish`; servo thread (or same loop) calls :meth:`tick`.
    """

    def __init__(
        self,
        servos: ServoController,
        *,
        dry_run: bool = False,
        search_enabled: bool | None = None,
    ) -> None:
        self._servos = servos
        self._dry_run = dry_run
        self._lock = threading.Lock()
        self._obs = TrackObservation(None, 1, 1, 0.0)
        self._phase = TrackPhase.SEARCHING
        self._on_target = False
        self._last_error: AimError | None = None
        self._last_target_time: float | None = None
        self._searching = False
        self._had_target_last_frame = False
        self._aim_state = AimPidState()
        self._last_lost_error: AimError | None = None
        self._search_started_at: float | None = None
        self._recenter_subphase = False

        use_search = SEARCH_ENABLED if search_enabled is None else search_enabled
        self._search: PanTiltSearch | CoverageSearch | None = None
        if use_search:
            pattern = SEARCH_PATTERN.strip().lower()
            if pattern == "smooth":
                pattern = "coverage"
            if pattern in ("coverage", "raster", "koopman"):
                self._search = CoverageSearch(
                    pan_min=PAN_MIN,
                    pan_max=PAN_MAX,
                    tilt_min=TILT_MIN,
                    tilt_max=TILT_MAX,
                    vfov_deg=SEARCH_COVERAGE_VFOV,
                    hfov_deg=SEARCH_COVERAGE_HFOV,
                    overlap=SEARCH_COVERAGE_OVERLAP,
                )
                logger.info(
                    "search %s slew %.1f°/frame (slower at pan center); %s",
                    pattern,
                    SEARCH_STEP_DEG,
                    self._search.describe(),
                )
            else:
                tilts = parse_tilt_angles(
                    SEARCH_TILT_ANGLES,
                    levels=SEARCH_TILT_LEVELS,
                    tilt_min=TILT_MIN,
                    tilt_max=TILT_MAX,
                )
                waypoints = build_search_waypoints_for_pattern(
                    pattern,
                    tilts,
                    SEARCH_PAN_STEPS,
                    pan_min=PAN_MIN,
                    pan_max=PAN_MAX,
                    tilt_min=TILT_MIN,
                    tilt_max=TILT_MAX,
                    square_first_half_deg=SEARCH_SQUARE_FIRST_HALF,
                )
                self._search = PanTiltSearch(waypoints, dwell_s=SEARCH_DWELL_S)
                logger.info(
                    "search %s: %d waypoints slew %.1f°/frame dwell=%.1fs "
                    "(tilts=%s pan_steps=%d first=%s)",
                    pattern,
                    len(waypoints),
                    SEARCH_STEP_DEG,
                    SEARCH_DWELL_S,
                    [round(t) for t in tilts],
                    SEARCH_PAN_STEPS,
                    waypoints[0] if waypoints else None,
                )
        if COAST_S > 0:
            logger.info(
                "track FSM coast %.2fs gain=%.2f then search (extra idle %.2fs)",
                COAST_S,
                COAST_GAIN,
                LOST_TARGET_S,
            )

    def publish(self, observation: TrackObservation) -> None:
        with self._lock:
            self._obs = observation

    def update(
        self,
        detection: Detection | None,
        frame_width: int,
        frame_height: int,
    ) -> None:
        """Legacy single-thread API: publish + one control tick."""
        self.publish(
            TrackObservation(
                detection,
                frame_width,
                frame_height,
                captured_mono=time.monotonic(),
            )
        )
        self.tick()

    @property
    def phase(self) -> TrackPhase:
        with self._lock:
            return self._phase

    @property
    def on_target(self) -> bool:
        with self._lock:
            return self._on_target

    @property
    def searching(self) -> bool:
        with self._lock:
            return self._searching

    @property
    def recenter_active(self) -> bool:
        with self._lock:
            return self._recenter_subphase

    @property
    def last_error(self) -> AimError | None:
        with self._lock:
            return self._last_error

    def _set_phase(self, phase: TrackPhase, *, recenter: bool = False) -> None:
        self._phase = phase
        self._recenter_subphase = recenter
        self._searching = phase == TrackPhase.SEARCHING

    def _apply_pose(self, pan: float, tilt: float, *, log_prefix: str) -> None:
        if self._dry_run:
            logger.info(
                "%s dry-run pan %.1f→%.1f tilt %.1f→%.1f",
                log_prefix,
                self._servos.pan,
                pan,
                self._servos.tilt,
                tilt,
            )
            return
        self._servos.set_pan(pan)
        self._servos.set_tilt(tilt)

    def _time_since_target(self, now: float) -> float | None:
        if self._last_target_time is None:
            return None
        return now - self._last_target_time

    def _coasting(self, now: float) -> bool:
        elapsed = self._time_since_target(now)
        return elapsed is not None and elapsed < COAST_S

    def _ready_for_search(self, now: float) -> bool:
        elapsed = self._time_since_target(now)
        if elapsed is None:
            return True
        return elapsed >= COAST_S + LOST_TARGET_S

    def _coast_motion(self, now: float) -> None:
        err = self._last_lost_error
        if err is None:
            return
        new_pan, new_tilt, self._on_target = aim_step(
            err,
            self._servos.pan,
            self._servos.tilt,
            self._aim_state,
            now=now,
            step_scale=COAST_GAIN,
        )
        if not self._on_target:
            self._apply_pose(new_pan, new_tilt, log_prefix="coast")

    def _idle_search(self, now: float) -> None:
        if self._search is None:
            self._set_phase(TrackPhase.SEARCHING)
            self._searching = False
            return

        if not self._ready_for_search(now):
            if self._coasting(now):
                self._set_phase(TrackPhase.COASTING)
            else:
                self._set_phase(TrackPhase.COASTING)
            return

        if not self._searching or self._search_started_at is None:
            self._search_started_at = now
            self._aim_state.reset()

        recenter = (
            self._last_lost_error is not None
            and SEARCH_RECENTER_S > 0
            and self._search_started_at is not None
            and now - self._search_started_at < SEARCH_RECENTER_S
        )
        self._set_phase(TrackPhase.SEARCHING, recenter=recenter)

        if recenter and self._last_lost_error is not None:
            new_pan, new_tilt, _ = aim_step(
                self._last_lost_error,
                self._servos.pan,
                self._servos.tilt,
                self._aim_state,
                now=now,
            )
            self._apply_pose(new_pan, new_tilt, log_prefix="recenter")
            return

        if isinstance(self._search, CoverageSearch):
            pan, tilt = self._search.next_pose(
                self._servos.pan,
                self._servos.tilt,
                max_step=SEARCH_STEP_DEG,
                arrive_deg=SEARCH_ARRIVE_DEG,
            )
        else:
            tgt_pan, tgt_tilt = self._search.target()
            pan, tilt = slew_toward(
                self._servos.pan,
                self._servos.tilt,
                tgt_pan,
                tgt_tilt,
                SEARCH_STEP_DEG,
            )
            self._search.notify_after_motion(
                now,
                pan,
                tilt,
                arrive_deg=SEARCH_ARRIVE_DEG,
            )
        self._apply_pose(pan, tilt, log_prefix="search")

    def tick(self, *, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            obs = self._obs
        self._tick_locked(obs, now)

    def _tick_locked(self, obs: TrackObservation, now: float) -> None:
        detection = obs.detection
        frame_width = max(1, obs.frame_width)
        frame_height = max(1, obs.frame_height)

        if detection is None:
            self._on_target = False
            if self._last_error is not None:
                self._last_lost_error = self._last_error
            self._last_error = None
            self._had_target_last_frame = False

            if self._coasting(now):
                self._set_phase(TrackPhase.COASTING)
                self._searching = False
                self._search_started_at = None
                self._coast_motion(now)
                return

            self._idle_search(now)
            return

        was_scanning = self._phase == TrackPhase.SEARCHING
        self._had_target_last_frame = True
        self._search_started_at = None
        self._last_lost_error = None
        if self._search is not None and was_scanning and self._ready_for_search(now):
            self._search.reset()

        self._last_target_time = now
        err = error_from_detection(detection, frame_width, frame_height)
        self._last_error = err
        self._set_phase(TrackPhase.TRACKING)

        new_pan, new_tilt, self._on_target = aim_step(
            err,
            self._servos.pan,
            self._servos.tilt,
            self._aim_state,
            now=now,
        )

        if self._on_target:
            logger.debug("on target ex=%.3f ey=%.3f", err.ex, err.ey)
            return

        self._apply_pose(new_pan, new_tilt, log_prefix="aim")

    def close(self) -> None:
        self._servos.close()