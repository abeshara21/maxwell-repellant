# Cat detection & training clips (Phase 2)

Detector and camera defaults: **[`cat_deterrent.ini`](cat_deterrent.ini)** ([CONFIG.md](CONFIG.md)).

Detect cats with the Pi camera, print image location, and auto-record short clips when a cat is in frame. Clips roll over when storage exceeds a configurable cap (default **1 GB**).

**Default detector on the Pi:** OpenCV **YOLOX ONNX** (~34 MB download). Pip’s `opencv-python-headless` has no Caffe (`readNetFromCaffe`), so we use `cv2.dnn.readNet` + ONNX — no PyTorch.

Clawing vs normal is **not** classified yet — generic cat detection now, then label clips offline for a future fine-tuned model.

`cat_watch.py` uses the **camera only** — it does **not** need I2C or ServoKit.  
This error appears when running **`manual_control.py`** (or servo tests) before I2C is enabled.

## Pi setup

```bash
sudo apt install -y python3-picamera2 libcamera-apps
cd ~/maxwell-repellant/cat-deterrent
```

### Raspberry Pi AI Camera (IMX500) on Pi 4 / 5

Object detection runs **on the camera sensor**, not the Pi CPU. Recommended for **`cat_track`** (every-frame boxes while panning).

```bash
sudo apt update
sudo apt install -y imx500-all python3-picamera2 python3-opencv python3-munkres
```

First boot with a new model can take a few minutes while firmware is cached. In [`cat_deterrent.ini`](cat_deterrent.ini):

```ini
[vision]
detector = imx500
imx500_model = /usr/share/imx500-models/imx500_network_yolo11n_pp.rpk
```

All prebuilt `.rpk` files: `ls /usr/share/imx500-models/` (install with `sudo apt install imx500-models`).

#### Which IMX500 model for cats?

| Model (PP) | COCO mAP (approx.) | Cat / small objects | Notes |
|------------|-------------------|---------------------|--------|
| **yolo11n_pp** | **0.37** | Best of the apt set | **Default** — use this first |
| nanodet_plus_416_pp | 0.32 | Often better on small / partial cats | Set `imx500_postprocess = nanodet`, leave bbox norm/order empty |
| yolov8n_pp | 0.28 | Weaker than 11n | Older; may miss lounging cats |
| ssd_mobilenetv2_pp | 0.22 | Weakest COCO | Not recommended for cats |
| efficientdet_lite0_pp | 0.25 | Mediocre | Rarely best for cats |

YOLO PP models: leave `imx500_bbox_norm` / `imx500_bbox_order` **empty** (auto) or use `true` + `xy`.  
Nanodet: `imx500_postprocess = nanodet`.

**Try YOLO11n on the Pi** (after `git pull`):

```bash
ls /usr/share/imx500-models/imx500_network_yolo11n_pp.rpk
python tools/imx500_probe.py 60   # point at cat — look for cat@...
```

If on-sensor models still miss your cat (distance, lighting, pose), use **CPU YOLOX** on the same AI Camera (no NPU infer, but often better cat recall on Pi 4):

```ini
[camera]
kind = standard

[vision]
detector = opencv
yolox_size = 416
det_conf = 0.35
fast_track = auto
track_detect_every = 2
```

Restart `cat_track.py`. Slower while scanning than IMX500, but OpenCV YOLOX can be more reliable on cats in practice. You can switch back to `detector = imx500` anytime.

**Long term:** train a **cat-only** (or pet) model and package it with Sony’s `imx500-package` tools — then only “cat” runs on the sensor (fewer misses, no COCO confusion with tv/bicycle).

Test with the vendor demo (optional):

```bash
git clone https://github.com/raspberrypi/picamera2.git
cd picamera2/examples/imx500
python imx500_object_detection_demo.py --model /usr/share/imx500-models/imx500_network_yolov8n_pp.rpk --bbox-normalization --bbox-order xy -r
```

Then run tracking:

```bash
python cat_track.py --preview-web
```

Logs should show `imx500 on-sensor infer every frame` and `detector backend: imx500`.

**CSI camera + venv:** `apt` installs `picamera2` for **system** Python. Use either:

```bash
python3 -m venv .venv --system-site-packages
source .venv/bin/activate
pip install -r requirements.txt
```

or: `pip install picamera2` inside an existing venv (if a wheel exists for your Python version).

```bash
pip install --upgrade pip
pip install -r requirements.txt
python -c "from picamera2 import Picamera2; print('picamera2 ok')"
```

Test the sensor before `cat_watch` (**Bookworm/Trixie:** `rpicam-hello`, not `libcamera-hello`):

```bash
rpicam-hello --timeout 5000
```

### Blue / wrong colors in `--preview-web`

OpenCV expects **BGR**. On some Pi + picamera2 builds, an extra `RGB→BGR` swap makes people look **blue** while `rpicam-hello` looks fine.

Tune **`swap_rb`** in [`cat_deterrent.ini`](cat_deterrent.ini) until preview matches `rpicam-hello` (often **`0`** on Pi 400). Use **`1`** if faces look red/blue tinted.

For **`cat_track`**, YOLO runs from **`detect_source = main_resize`** by default (same view as preview, resized only on inference frames). Use **`hardware_lores`** if you need slightly lower CPU.

```bash
export CAT_DETERRENT_SWAP_RB=1   # force RGB→BGR for preview
export CAT_DETERRENT_TRACK_DETECT_SOURCE=hardware_lores
```

First `cat_watch` run downloads **YOLOX** into `data/models/` (~34 MB), or run `python tools/download_models.py`.

Pi 3 uses 416×416 input by default; override with `export CAT_DETERRENT_YOLOX_SIZE=640`.

Manual download:

```bash
mkdir -p data/models
wget -O data/models/object_detection_yolox_2022nov.onnx \
  "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/object_detection_yolox/object_detection_yolox_2022nov.onnx"
```

### If `pip` hangs on a huge `torch` download

That means **ultralytics** is being installed. Stop with Ctrl+C, then:

```bash
pip cache purge
pip uninstall -y torch ultralytics 2>/dev/null || true
pip install -r requirements-vision.txt
pip install -r requirements-hardware.txt
```

Use OpenCV only (recommended on **Pi 3**):

```bash
export CAT_DETERRENT_DETECTOR=opencv
python cat_watch.py
```

Optional YOLO (Pi 4+, stable network, long timeout):

```bash
pip install --default-timeout=600 -r requirements-vision-yolo.txt
export CAT_DETERRENT_DETECTOR=yolo
```

**Python 3.13** on the Pi can make huge wheels harder to install; if installs keep failing, recreate the venv with 3.11:

```bash
sudo apt install -y python3.11-venv
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python cat_watch.py
```

| Option | Purpose |
|--------|---------|
| `--detector opencv` | Force MobileNet (no PyTorch) |
| `--detector yolo` | Force Ultralytics (must be installed) |
| `--preview-web` | **Recommended on Pi:** browser live view at `http://<pi-ip>:8765/` |
| `--preview` | Desktop OpenCV window only if `pip install opencv-python` (not headless) |
| `--no-record` | Detection only, no files |
| `--data-dir PATH` | Clip folder (default `data/clips`) |
| `--max-bytes N` | Rolling cap in bytes |
| `--conf 0.45` | Detection threshold |
| `--video-file path` | Test from file instead of camera |

### Env vars

```bash
export CAT_DETERRENT_DATA_DIR=data/clips
export CAT_DETERRENT_MAX_CLIP_GB=1
export CAT_DETERRENT_DETECTOR=opencv
```

When the cap is exceeded, **oldest** `.mp4` + `.json` pairs are deleted.

## Output

Each saved event:

- `clip_YYYYMMDD_HHMMSS_cat.mp4` — video
- `clip_YYYYMMDD_HHMMSS_cat.json` — metadata + normalized bbox trail (`bbox_samples`)

Label for training:

```bash
python tools/label_clip.py data/clips/clip_20251128_120000_cat.json clawing
python tools/label_clip.py data/clips/clip_20251128_120500_cat.json normal
```

## Dev on Windows (no hardware)

```bash
pip install -r requirements-vision.txt
python cat_watch.py --mock --no-record
```

Use a local video with a cat:

```bash
python cat_watch.py --video-file sample.mp4 --data-dir data/clips
```

## Phase 3 — closed-loop aiming

Pan/tilt tracking from detections: see **[TRACKING.md](TRACKING.md)** and run `python cat_track.py`.

`cat_watch` uses `CAT_DETERRENT_DETECT_EVERY` (default 2) for clip labeling. **`cat_track`** uses `CAT_DETERRENT_TRACK_DETECT_EVERY` (default 5 on Pi 3) plus fast optical-flow tracking between YOLO frames — see TRACKING.md for latency tuning.

## Next steps

- Collect labeled clips (clawing vs normal).
- Fine-tune YOLO or train a small behavior classifier on crops / clips.
- Tune aim gains on the rig; add pump-on-target when tracking is stable.