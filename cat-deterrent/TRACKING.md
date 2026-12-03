# Closed-loop tracking (Phase 3)

Drive pan/tilt so the **best cat detection** moves toward the center of the frame. **No automatic pump** in v1 — use `manual_control.py` for water bursts.

## Prerequisites

1. Phase 1 servos tuned (`hardware/config.py`, `manual_control.py`).
2. Phase 2 detection working (`cat_watch.py --preview-web` or mock).

`cat_track.py` needs **I2C + ServoKit** when not using `--mock` / `--dry-servos`.

## Run on the Pi

```bash
cd ~/maxwell-repellant/cat-deterrent
source .venv/bin/activate
python cat_track.py --preview-web
```

Logs show `tracking` or `LOCKED` when the bbox center is inside the aim deadband. The browser preview draws a **crosshair** and a yellow ring when **on target**.

## Dev / bench (no hardware)

```bash
python cat_track.py --mock --dry-servos --preview-web
```

With a test video:

```bash
python cat_track.py --mock --dry-servos --video-file sample.mp4
```

Servo angles stay mocked; `--dry-servos` prints pan/tilt commands that would be sent.

## Tuning

Defaults live in `control/config.py` (override with env vars):

| Constant | Env | Default |
|----------|-----|---------|
| Pan P-gain | `CAT_DETERRENT_AIM_KP_PAN` | 40 (° per unit normalized error) |
| Tilt P-gain | `CAT_DETERRENT_AIM_KP_TILT` | 40 |
| Max step per frame | `CAT_DETERRENT_AIM_MAX_STEP` | 4° |
| Deadband | `CAT_DETERRENT_AIM_DEADBAND` | 0.10 (normalized) |
| Pan sign flip | `CAT_DETERRENT_PAN_AIM_INVERT` | `true` (matches swapped left/right in manual control) |
| Tilt sign flip | `CAT_DETERRENT_TILT_AIM_INVERT` | `false` |

Start conservative on Pi 3: small `AIM_MAX_STEP`, moderate gains, then increase until tracking is stable without oscillation.

## Safety

- Stop with **Ctrl+C** — tracker closes servos cleanly.
- Verify mechanical limits with `manual_control.py` before running closed-loop at speed.
- Pump firing when centered is **not** implemented; future hook is `ClosedLoopTracker.on_target`.

## Module map

- `control/config.py` — gains, deadband, invert flags
- `control/aim_mapper.py` — normalized error → bounded pan/tilt step
- `control/closed_loop.py` — `ClosedLoopTracker` + `ServoController`
- `cat_track.py` — camera + detector + tracker loop (mirrors `cat_watch.py`)