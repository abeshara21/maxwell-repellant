#!/usr/bin/env python3
"""Verify Pi I2C before wiring PCA9685 / ServoKit."""

from __future__ import annotations

import subprocess
import sys

from hardware.i2c_check import I2C_DEVICE, format_i2c_help


def main() -> int:
    print(format_i2c_help())
    if not I2C_DEVICE.exists():
        return 1
    try:
        out = subprocess.run(
            ["i2cdetect", "-y", "1"],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        print(out.stdout)
        if " 40 " in out.stdout or "\n40" in out.stdout:
            print("PCA9685 usually shows as address 0x40 — detected.")
        else:
            print("0x40 not seen — check PCA9685 power, SDA/SCL, and common GND.")
    except FileNotFoundError:
        print("Install: sudo apt install -y i2c-tools")
        return 1
    except subprocess.CalledProcessError:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())