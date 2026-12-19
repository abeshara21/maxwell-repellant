"""Bridge gaps between sparse detector runs and brief missed inferences."""

from __future__ import annotations

from dataclasses import dataclass

from vision.types import Detection


@dataclass
class HeldDetection:
    """Detection passed to the tracker, fresh or held from cache."""

    detection: Detection
    fresh: bool


class DetectionHold:
    """
    Keep aiming at the last cat bbox when inference skips frames or misses once.

    Clears after hold time expires or enough consecutive empty inference cycles.
    """

    def __init__(self, *, hold_s: float, miss_cycles: int) -> None:
        self._hold_s = max(0.0, hold_s)
        self._miss_cycles = max(1, miss_cycles)
        self._cached: Detection | None = None
        self._cached_at = 0.0
        self._miss_streak = 0

    @property
    def using_hold(self) -> bool:
        return self._cached is not None and self._miss_streak > 0

    def resolve(
        self,
        best: Detection | None,
        *,
        now: float,
        ran_inference: bool,
        trusted: bool = True,
    ) -> HeldDetection | None:
        if best is not None:
            self._cached = best
            self._cached_at = now
            if trusted:
                self._miss_streak = 0
            return HeldDetection(best, fresh=trusted)

        if self._cached is None:
            return None

        age = now - self._cached_at
        if ran_inference:
            self._miss_streak += 1
        min_age = min(self._hold_s * 0.35, 0.5) if self._hold_s > 0 else 0.4
        if self._miss_streak >= self._miss_cycles and age > min_age:
            self._cached = None
            return None

        if age > self._hold_s:
            self._cached = None
            return None

        return HeldDetection(self._cached, fresh=False)