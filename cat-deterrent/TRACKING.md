# Closed-loop tracking (Phase 3)

Drive pan/tilt so the **best cat detection** moves toward the center of the frame. Optional **auto splash** when the cat is locked in the aim deadband.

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

**Primary:** edit **[`cat_deterrent.ini`](cat_deterrent.ini)** (see [CONFIG.md](CONFIG.md)). Env vars and CLI flags still override the file.

Legacy reference — env names loaded from the INI:

| Constant | Env | Default |
|----------|-----|---------|
| PID aim | `CAT_DETERRENT_AIM_PID` | `true` |
| Pan P / I / D | `CAT_DETERRENT_AIM_KP_PAN`, `KI_PAN`, `KD_PAN` | 28, 1.2, 10 |
| Motion lead | `CAT_DETERRENT_AIM_LEAD_S` | 0.15 s |
| Max step (near / far) | `CAT_DETERRENT_AIM_MAX_STEP`, `MAX_STEP_FAR` | 3°, 6° |
| Deadband | `CAT_DETERRENT_AIM_DEADBAND` | 0.10 |
| YOLO while tracking | `CAT_DETERRENT_TRACK_DETECT_WHILE_TRACK` | 2 frames |

### Raspberry Pi AI Camera (IMX500)

Set **`detector = imx500`** in the ini (see [VISION.md](VISION.md)). `cat_track` reads cat boxes from **capture metadata** each frame — no CPU YOLO, no `async_detect`. Use **`search.pattern = smooth`** for continuous lawnmower scan with faster edge slew.

### Following a moving cat

- **IMX500:** bbox every frame from the sensor; set `fast_track = off` unless you want extra flow smoothing.
- **Optical flow / MOSSE** (`fast_track = auto`) updates the bbox every control frame between YOLO runs.
- **PID + lead** in `[aim]`: D damps overshoot; I removes steady offset; `lead_s` aims ahead of bbox velocity.
- **`track_detect_while_track`** runs sync YOLO more often while a cat is already locked (every N control frames).
- Cat still outruns the rig: raise `max_step_far_deg` or `kp_*`, or `control_fps`. Servos oscillate: lower `kp_*` or raise `kd_*`.

### Track state machine (TRACKING → COASTING → SEARCHING)

1. **TRACKING** — fresh or held bbox; PID/lead aims at the cat.
2. **COASTING** — no bbox (after detection hold expires); keeps slewing toward the **last** offset at reduced gain for `COAST_S` (~0.5–1.0 s) so 1–2 empty inference frames from motion blur do not restart a scan.
3. **SEARCHING** — optional **recenter** toward the last cat direction, then the lawnmower / waypoint pattern.

Re-acquiring a cat during coast or search jumps back to **TRACKING** without resetting the whole scan pattern unless you were already in **SEARCHING**.

### Servo rate vs camera (decoupled control)

By default on **IMX500**, capture runs as fast as Picamera2 delivers frames while a **50 Hz** background thread (`SERVO_HZ`) runs `ClosedLoopTracker.tick()`. The camera thread only publishes the latest `TrackObservation`. Use `--sync-control` or `decouple_servos = false` to run servos on the capture thread at `CONTROL_FPS`.

**Pan/tilt sign:** if the rig moves *away* from the cat, set `pan_invert` / `tilt_invert` in `[aim]` (printed at startup).

### Idle search (no cat)

When nothing is detected through hold + coast, the rig **scans pan** at several **tilt** heights.

| Constant | Env | Default |
|----------|-----|---------|
| Coast before scan | `CAT_DETERRENT_COAST_S` | 0.85 s (IMX500) |
| Coast slew scale | `CAT_DETERRENT_COAST_GAIN` | 0.55 |
| Servo thread rate | `CAT_DETERRENT_SERVO_HZ` | 50 |
| Decouple servos | `CAT_DETERRENT_DECOUPLE_SERVOS` | `true` (IMX500) |
| Search on | `CAT_DETERRENT_SEARCH_ENABLED` | `true` |
| Slew per control frame | `CAT_DETERRENT_SEARCH_MAX_STEP` | 4° |
| Arrive tolerance | `CAT_DETERRENT_SEARCH_ARRIVE_DEG` | 2° |
| Dwell at each waypoint | `CAT_DETERRENT_SEARCH_DWELL_S` | same as `SEARCH_INTERVAL_S` (1 s) |
| Legacy dwell alias | `CAT_DETERRENT_SEARCH_INTERVAL_S` | 1 s |
| Pan rings from center | `CAT_DETERRENT_SEARCH_PAN_STEPS` | 5 (center, then ±steps outward) |
| Pattern | `CAT_DETERRENT_SEARCH_PATTERN` | `square` (`spiral`, `sweep` legacy) |
| First square half-width (°) | `CAT_DETERRENT_SEARCH_SQUARE_HALF` | 0 = auto |
| Tilt levels | `CAT_DETERRENT_SEARCH_TILT_LEVELS` | 3 (evenly between `TILT_MIN`/`TILT_MAX`) |
| Tilt list override | `CAT_DETERRENT_SEARCH_TILTS` | *(empty)* — e.g. `45,90,135` |
| Extra idle after coast | `CAT_DETERRENT_LOST_TARGET_S` | 0 s |

Disable search: `python cat_track.py --no-search` or `CAT_DETERRENT_SEARCH_ENABLED=0`.

**`pattern = coverage`** (default) is a continuous lawnmower. Tilt rows are spaced from the camera vertical field of view (`coverage_vfov`, `coverage_overlap`) so the whole servo range is actually seen, rows run center-out, and pan slows near the middle of the limits (where a cat is more likely). `dwell_s` is not used. `square`, `spiral`, and `sweep` still slew waypoint to waypoint; lower `SEARCH_MAX_STEP` and `SEARCH_DWELL_S` to smooth those.

**Default `async_detect = false`** — sync YOLO every `track_detect_every` control frames (same behaviour as `--sync-detect`). That is the reliable setting on the Pi.

With **`async_detect = true`**, inference runs on a background thread between those sync frames so the scan stays smoother; while **SEARCH** is active the loop still runs **sync** YOLO every `track_detect_every` frames on the **live** frame (async alone is too slow to catch cats). Empty async results do not clear the tracker while locked on a target. `--no-search` always uses sync.

### Detection hold (avoid search “skipping over” the cat)

YOLO inference for `cat_track` runs every **N** frames (`CAT_DETERRENT_TRACK_DETECT_EVERY`, not `CAT_DETERRENT_DETECT_EVERY` used by `cat_watch`). **Fast track** (optical flow / MOSSE) updates the bbox between YOLO frames only; an empty YOLO result **clears** fast track immediately (no phantom boxes).

### Latency / Pi pipeline

| Constant | Env | Default |
|----------|-----|---------|
| Detect every N frames (track) | `CAT_DETERRENT_TRACK_DETECT_EVERY` | 5 on Pi 3 prototype, 3 otherwise |
| Lores detect size | `CAT_DETERRENT_CAM_LORES_WIDTH` / `HEIGHT` | 320×240 |
| Picamera buffer count | `CAT_DETERRENT_CAM_BUFFER_COUNT` | 2 (use `1` for lowest latency) |
| Fixed exposure (µs) | `CAT_DETERRENT_CAM_EXPOSURE_US` | *(unset = auto AE)* |
| Fast bbox backend | `CAT_DETERRENT_FAST_TRACK` | `auto` (`flow` or `mosse`) |
| Fast track failures to drop | `CAT_DETERRENT_FAST_TRACK_FAIL_FRAMES` | 5 |
| Control loop FPS cap | `CAT_DETERRENT_CONTROL_FPS` | min(`CAM_FPS`, 30) |
| Browser preview FPS | `CAT_DETERRENT_PREVIEW_FPS` or `--preview-fps` | 12 |

Background capture (`AsyncCameraStream`) and dual Picamera2 streams are enabled automatically. Debug serial capture: `--sync-camera`.

**Pi 3 + Camera V2 starter profile:**

```bash
export CAT_DETERRENT_TRACK_DETECT_EVERY=5
export CAT_DETERRENT_FAST_TRACK=auto
export CAT_DETERRENT_CAM_LORES_WIDTH=320
export CAT_DETERRENT_CAM_LORES_HEIGHT=240
export CAT_DETERRENT_CAM_BUFFER_COUNT=2
export CAT_DETERRENT_PREVIEW_FPS=12
export CAT_DETERRENT_CAM_FPS=20
python cat_track.py --preview-web
```

Camera Module 3 / global shutter can push higher `CAM_FPS`; fix exposure only if motion blur hurts tracking.

**Detection input:** `[vision] detect_source` in [`cat_deterrent.ini`](cat_deterrent.ini) — default **`main_resize`** runs YOLO on the same preview frame (downscaled only on inference ticks). Use **`hardware_lores`** to shave a little CPU. Set **`swap_rb = 0`** if preview faces look blue after a pull.

### Detection hold (search gating)

| Constant | Env | Default |
|----------|-----|---------|
| Hold last bbox | `CAT_DETERRENT_TRACK_HOLD_S` | auto: `(TRACK_DETECT_EVERY×4)/FPS + 0.75s` |
| Drop after empty runs | `CAT_DETERRENT_TRACK_MISS_CYCLES` | 3 consecutive inference frames with no cat |

While **HOLD** shows, search is gated after a miss. With fast track active, preview usually shows **FLOW** or **MOSSE** instead of a frozen box.

If scans still pass over cats, increase `TRACK_HOLD_S` or `TRACK_MISS_CYCLES`, or lower `CAT_DETERRENT_TRACK_DETECT_EVERY`.

Start conservative on Pi 3: small `AIM_MAX_STEP`, moderate gains, then increase until tracking is stable without oscillation.

## Auto pump (splash)

**Off by default.** Test water with `manual_control.py` first.

```bash
python cat_track.py --preview-web --fire
# log bursts without relay:
python cat_track.py --mock --fire --dry-pump
```

| Constant | Env | Default |
|----------|-----|---------|
| Enable | `CAT_DETERRENT_PUMP_AUTO` or `--fire` | off |
| Burst length | `PUMP_BURST_DURATION` in `hardware/config.py` | 0.5 s |
| Cooldown between bursts | `CAT_DETERRENT_PUMP_COOLDOWN_S` | 4 s |
| Locked time before first burst | `CAT_DETERRENT_PUMP_LOCK_S` | 0.35 s |
| Min detection confidence | `CAT_DETERRENT_PUMP_MIN_CONF` | same as detector conf |
| Require YOLO saw a cat this track | `CAT_DETERRENT_PUMP_REQUIRE_YOLO` | `true` (flow-only lock OK once YOLO hit) |

Bursts only when **on target**, **not searching**, and cooldown elapsed. Preview shows **SPLASH** while the relay is on.

To allow splash while tracking on optical flow only: `export CAT_DETERRENT_PUMP_REQUIRE_YOLO=0` (less safe).

## Safety

- Stop with **Ctrl+C** — pump and servos shut down cleanly.
- Verify mechanical limits with `manual_control.py` before running closed-loop at speed.
- Start with `--dry-pump` or dry lines before enabling `--fire` on a loaded pump.

## Module map

- `control/config.py` — gains, deadband, invert flags
- `control/aim_mapper.py` — normalized error → bounded pan/tilt step
- `vision/async_camera.py` — threaded latest main + lores frames
- `vision/bbox_fast_tracker.py` — optical flow / MOSSE between YOLO runs
- `vision/bbox_scale.py` — map lores detections to main resolution
- `control/detection_hold.py` — reuse last bbox across sparse / missed inference
- `control/search_pattern.py` — pan sweep waypoints at multiple tilts
- `control/pump_gate.py` — non-blocking auto burst when locked on target
- `control/closed_loop.py` — `ClosedLoopTracker` + search + `ServoController`
- `cat_track.py` — camera + detector + tracker loop (mirrors `cat_watch.py`)