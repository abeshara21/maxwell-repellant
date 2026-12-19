# Configuration

All tunable parameters live in **[`cat_deterrent.ini`](cat_deterrent.ini)** with inline comments describing each value.

## Quick start

1. Edit `cat_deterrent.ini` in this directory (on the Pi: `~/maxwell-repellant/cat-deterrent/`).
2. Restart `cat_track.py`, `cat_watch.py`, or `manual_control.py`.

No rebuild required — settings load at process start.

## Override order (highest wins)

1. Shell environment variables (`export CAT_DETERRENT_AIM_KP_PAN=30`)
2. Values in `cat_deterrent.ini`
3. Built-in code defaults (if a key is missing from the file)

## Alternate config path

```bash
export CAT_DETERRENT_CONFIG=/home/pi/my_cat.ini
python cat_track.py --preview-web
```

## Sections in `cat_deterrent.ini`

| Section | Used by |
|---------|---------|
| `[platform]` | Pi profile hints |
| `[hardware]` | Servo limits, relay pin, pump burst duration |
| `[camera]` | Resolution, FPS, `kind` (`standard` / `imx500`) |
| `[vision]` | Detector (`imx500` AI Camera, opencv, yolo), clips, fast track |
| `[tracking]` | Control loop and preview FPS (`cat_track`) |
| `[aim]` | Pan/tilt tracking gains and deadband |
| `[track_hold]` | Bbox hold / search delay when cat lost |
| `[search]` | Idle scan (`smooth`/`coverage`, `square`, `spiral`, `sweep`) |
| `[pump]` | Auto splash when locked on target |

CLI flags (e.g. `cat_track.py --fire`, `--conf`, `--width`) still apply on top where supported.

## Legacy env names

The INI loader sets the same `CAT_DETERRENT_*` variables documented in [TRACKING.md](TRACKING.md) and [VISION.md](VISION.md), so existing Pi `export` snippets keep working.