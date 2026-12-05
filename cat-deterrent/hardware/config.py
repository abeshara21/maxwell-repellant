"""GPIO, I2C, and timing constants for the cat deterrent hardware."""

from __future__ import annotations

import os

from config.bootstrap import ensure_loaded

ensure_loaded()


def _int(key: str, default: int) -> int:
    raw = os.environ.get(key, "").strip()
    return int(raw) if raw else default


def _float(key: str, default: float) -> float:
    raw = os.environ.get(key, "").strip()
    return float(raw) if raw else default


def _bool(key: str, default: bool) -> bool:
    raw = os.environ.get(key, "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


SERVO_PAN_CHANNEL = 0
SERVO_TILT_CHANNEL = 1
RELAY_PIN = _int("CAT_DETERRENT_RELAY_PIN", 17)
# gpiozero active_high: True = high-level trigger (IN high energizes relay).
RELAY_ACTIVE_HIGH = _bool("CAT_DETERRENT_RELAY_ACTIVE_HIGH", False)

PAN_MIN = _int("CAT_DETERRENT_PAN_MIN", 10)
PAN_MAX = _int("CAT_DETERRENT_PAN_MAX", 170)
TILT_MIN = _int("CAT_DETERRENT_TILT_MIN", 10)
TILT_MAX = _int("CAT_DETERRENT_TILT_MAX", 170)

PAN_STEP = _int("CAT_DETERRENT_PAN_STEP", 5)
TILT_STEP = _int("CAT_DETERRENT_TILT_STEP", 5)

PUMP_BURST_DURATION = _float("CAT_DETERRENT_PUMP_BURST_S", 0.5)

PCA9685_I2C_ADDRESS = 0x40
SERVO_CHANNELS = 16