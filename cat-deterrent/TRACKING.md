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

### Idle search (no cat)

When nothing is detected, the rig **scans pan** at several **tilt** heights, advancing one pose every interval. After a cat disappears, search waits `LOST_TARGET_S` so brief dropouts do not jerk the servos.

| Constant | Env | Default |
|----------|-----|---------|
| Search on | `CAT_DETERRENT_SEARCH_ENABLED` | `true` |
| Step interval | `CAT_DETERRENT_SEARCH_INTERVAL_S` | 2 s |
| Pan positions per tilt | `CAT_DETERRENT_SEARCH_PAN_STEPS` | 5 (min→max) |
| Tilt levels | `CAT_DETERRENT_SEARCH_TILT_LEVELS` | 3 (evenly between `TILT_MIN`/`TILT_MAX`) |
| Tilt list override | `CAT_DETERRENT_SEARCH_TILTS` | *(empty)* — e.g. `45,90,135` |
| Pause after last cat | `CAT_DETERRENT_LOST_TARGET_S` | 3 s |

Disable search: `python cat_track.py --no-search` or `CAT_DETERRENT_SEARCH_ENABLED=0`.

### Detection hold (avoid search “skipping over” the cat)

Inference runs every **N** frames (`CAT_DETERRENT_DETECT_EVERY` in `vision/config.py`). A single empty result or a skipped frame must not start a pan scan while the cat may still be in view.

| Constant | Env | Default |
|----------|-----|---------|
| Hold last bbox | `CAT_DETERRENT_TRACK_HOLD_S` | auto: `(DETECT_EVERY×4)/FPS + 0.75s` |
| Drop after empty runs | `CAT_DETERRENT_TRACK_MISS_CYCLES` | 3 consecutive inference frames with no cat |

While holding, the tracker keeps aiming at the **last** bbox (preview shows **HOLD**). Search only begins after the hold is cleared **and** `LOST_TARGET_S` elapses.

If scans still pass over cats, increase `TRACK_HOLD_S` or `TRACK_MISS_CYCLES`, or lower `CAT_DETERRENT_DETECT_EVERY` so detections refresh more often.

Start conservative on Pi 3: small `AIM_MAX_STEP`, moderate gains, then increase until tracking is stable without oscillation.

## Safety

- Stop with **Ctrl+C** — tracker closes servos cleanly.
- Verify mechanical limits with `manual_control.py` before running closed-loop at speed.
- Pump firing when centered is **not** implemented; future hook is `ClosedLoopTracker.on_target`.

## Module map

- `control/config.py` — gains, deadband, invert flags
- `control/aim_mapper.py` — normalized error → bounded pan/tilt step
- `control/detection_hold.py` — reuse last bbox across sparse / missed inference
- `control/search_pattern.py` — pan sweep waypoints at multiple tilts
- `control/closed_loop.py` — `ClosedLoopTracker` + search + `ServoController`
- `cat_track.py` — camera + detector + tracker loop (mirrors `cat_watch.py`)