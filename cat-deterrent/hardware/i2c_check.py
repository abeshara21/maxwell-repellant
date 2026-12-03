"""Pre-flight checks before Adafruit Blinka opens I2C (PCA9685 / ServoKit)."""

from __future__ import annotations

import os

try:
    import grp
except ModuleNotFoundError:
    grp = None  # non-Linux dev (mock mode)
import subprocess
from pathlib import Path

I2C_DEVICE = Path("/dev/i2c-1")


def _user_in_group(name: str) -> bool:
    if grp is None:
        return True
    try:
        gid = grp.getgrnam(name).gr_gid
        return gid in os.getgroups()
    except KeyError:
        return False


def i2c_status() -> list[str]:
    """Human-readable checklist lines (empty if I2C looks ready)."""
    issues: list[str] = []
    if not I2C_DEVICE.exists():
        issues.append(
            f"{I2C_DEVICE} is missing — enable I2C: "
            "sudo raspi-config → Interface Options → I2C → Yes, then reboot."
        )
        issues.append("Quick enable: sudo raspi-config nonint do_i2c 0 && sudo reboot")
        return issues

    if not os.access(I2C_DEVICE, os.R_OK | os.W_OK):
        issues.append(
            f"No permission to use {I2C_DEVICE}. "
            "sudo usermod -aG i2c $USER, then log out/in (or reboot)."
        )
        issues.append("Temporary test: sudo python manual_control.py --line")

    if not _user_in_group("i2c"):
        issues.append("Current session is not in the 'i2c' group (fix with usermod, then re-login).")

    try:
        subprocess.run(
            ["i2cdetect", "-y", "1"],
            check=True,
            capture_output=True,
            timeout=5,
        )
    except FileNotFoundError:
        issues.append("Install i2c-tools: sudo apt install -y i2c-tools")
    except subprocess.CalledProcessError as exc:
        issues.append(f"i2cdetect failed ({exc.returncode}); I2C may be disabled or busy.")

    return issues


def assert_i2c_ready() -> None:
    issues = i2c_status()
    if issues:
        body = "\n  - ".join([""] + issues)
        raise RuntimeError(
            "PCA9685 needs Linux I2C (GPIO2=SDA, GPIO3=SCL). Problems:" + body
        )


def format_i2c_help() -> str:
    issues = i2c_status()
    if not issues:
        return f"I2C OK: {I2C_DEVICE} accessible."
    return "I2C issues:\n  - " + "\n  - ".join(issues)