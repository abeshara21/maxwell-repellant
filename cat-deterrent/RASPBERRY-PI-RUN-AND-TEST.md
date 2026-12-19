# Raspberry Pi — setup, dependencies, and testing

This guide covers **Raspberry Pi 4 (or 5)** with the **Raspberry Pi AI Camera (IMX500)** — the default in [`cat_deterrent.ini`](cat_deterrent.ini). There is also a short **Phase 1-only** path (servos + relay, no camera) at the bottom.

Wiring details: [`cat-deterrent-hardware.md`](../cat-deterrent-hardware.md).

---

## Pi 4 + AI Camera — step-by-step

### What you need

| Item | Notes |
|------|--------|
| Raspberry Pi 4 (2 GB+ RAM) or Pi 5 | 64-bit Raspberry Pi OS (Bookworm or newer) |
| Raspberry Pi AI Camera | IMX500; CSI cable seated with latch closed |
| PCA9685 + 2× MG90S | Pan/tilt; servo **5 V** on driver V+, common GND with Pi |
| Relay module + pump | GPIO **17** (configurable in ini); match `relay_active_high` |
| PSU | Official Pi supply + separate 5 V/12 V for servos/pump as designed |
| Network | Wi‑Fi or Ethernet; SSH from a laptop is fine |

**Safety:** No water in the line until pan/tilt and relay behave. Point the nozzle away from people and electronics.

---

### Step 1 — Flash and first boot (once)

1. Use **Raspberry Pi Imager** → **Raspberry Pi OS (64-bit)**.
2. Gear icon: set hostname, user/password, **Enable SSH**, Wi‑Fi if needed.
3. Boot the Pi, complete the wizard, then update:

```bash
sudo apt update
sudo apt full-upgrade -y
sudo reboot
```

4. Note the IP (for SSH):

```bash
hostname -I
```

From your PC: `ssh YOUR_USER@THE_IP`

---

### Step 2 — Enable I2C (servo driver)

```bash
sudo raspi-config
```

- **Interface Options** → **I2C** → **Yes** → Finish.

```bash
sudo reboot
```

After reboot, with the PCA9685 powered and wired:

```bash
sudo i2cdetect -y 1
```

You should see **`40`** (PCA9685). If not, check SDA/SCL (GPIO 2/3), 3.3 V to board VCC, and common ground.

Optional:

```bash
sudo usermod -aG gpio,i2c $USER
```

Log out and back in so group membership applies.

---

### Step 3 — Install system packages (camera + IMX500 + tools)

These packages are **not** fully replaceable by `pip` on the Pi — especially **picamera2** and **imx500**.

```bash
sudo apt install -y \
  python3-venv python3-pip python3-dev \
  python3-picamera2 libcamera-apps \
  imx500-all \
  python3-opencv python3-munkres \
  i2c-tools git
```

On **Raspberry Pi OS Trixie** (Debian 13), the old package **`libgpiod2` does not exist** (replaced by `libgpiod3` / `gpiod`). You do **not** need it for this project — the relay uses **RPi.GPIO**. Optional: `sudo apt install gpiod` for the `gpioinfo` CLI.

Install the **model pack** if `/usr/share/imx500-models/` is empty or YOLOv8n is missing:

```bash
sudo apt install imx500-models
ls /usr/share/imx500-models/*.rpk
```

Point **`imx500_model`** in `cat_deterrent.ini` at one of those files (e.g. `imx500_network_yolo11n_pp.rpk` if YOLOv8n is not packaged on your OS). Newer `cat_track` can **auto-pick** the first installed COCO detector if the ini path is missing — run `git pull` for that fix.

**First time** with a given `.rpk` model, the IMX500 may spend **several minutes** loading firmware (one-time cache). That is normal.

**Quick camera checks (optional):**

```bash
rpicam-hello --timeout 5000
```

AI Camera object-detection smoke test (optional, from Raspberry Pi’s examples repo):

```bash
git clone --depth 1 https://github.com/raspberrypi/picamera2.git /tmp/picamera2
cd /tmp/picamera2/examples/imx500
python3 imx500_object_detection_demo.py \
  --model /usr/share/imx500-models/imx500_network_yolov8n_pp.rpk \
  --bbox-normalization --bbox-order xy -r
```

Ctrl+C to exit. If this works, `cat_track` can use the same model path.

---

### Step 4 — Clone the project

```bash
cd ~
git clone https://github.com/abeshara21/maxwell-repellant.git
cd maxwell-repellant/cat-deterrent
git pull   # if you already cloned earlier
```

---

### Step 5 — Python virtualenv (use system site packages)

`picamera2` and IMX500 support are installed for **system** Python. Create the venv with:

```bash
cd ~/maxwell-repellant/cat-deterrent
python3 -m venv .venv --system-site-packages
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

Verify:

```bash
python -c "from picamera2 import Picamera2; print('picamera2 OK')"
python -c "from picamera2.devices import IMX500; print('IMX500 OK')"
```

Every new SSH session:

```bash
cd ~/maxwell-repellant/cat-deterrent
source .venv/bin/activate
```

---

### Step 6 — Configure the rig (`cat_deterrent.ini`)

Defaults target **Pi 4 + AI Camera**. Confirm or edit on the Pi:

| Section | Important keys |
|---------|----------------|
| `[vision]` | `detector = imx500`, `imx500_model = /usr/share/imx500-models/imx500_network_yolov8n_pp.rpk` |
| `[hardware]` | `pan_min` / `pan_max` / `tilt_min` / `tilt_max`, `relay_active_high` |
| `[search]` | `pattern = smooth` (continuous scan), `max_step_deg` |
| `[camera]` | `fps = 20`, `buffer_count = 1` (low latency) |

**Camera Module V2 (no AI camera):** set `detector = opencv`, `kind = standard`, `pattern = coverage`, and see [VISION.md](VISION.md).

Do **not** set `CAT_DETERRENT_MOCK=1` on the Pi unless you are bench-testing without hardware.

---

### Step 7 — Phase 1 smoke tests (servos + relay)

With venv active, still in `cat-deterrent`:

**Pan:**

```bash
python -c "
from hardware.servo_controller import ServoController
s = ServoController(mock=False)
s.set_pan(45)
input('Pan 45° — Enter for 135°...')
s.set_pan(135)
s.set_pan(90)
s.close()
"
```

**Tilt:** same pattern with `set_tilt`.

**Relay (dry — no water yet):**

```bash
python -c "
from hardware.pump_controller import PumpController
import time
p = PumpController(mock=False)
input('Enter for 0.5 s relay pulse...')
p.burst(0.5)
p.close()
"
```

**Full manual control:**

```bash
python manual_control.py --line
```

Use `right`, `up`, `center`, `status`, `quit`. Tune angle limits in **`cat_deterrent.ini`** `[hardware]` if servos buzz at the ends.

---

### Step 8 — Vision only (camera + detection, no servos)

```bash
python cat_watch.py --preview-web
```

Open `http://<pi-ip>:8765/` in a browser. Adjust `det_conf` and `swap_rb` in the ini if colours or boxes look wrong.

---

### Step 9 — Full tracking (`cat_track`)

Dry servos first (prints angles, does not move motors):

```bash
python cat_track.py --preview-web --dry-servos
```

Live pan/tilt:

```bash
python cat_track.py --preview-web
```

You should see logs like:

- `imx500: model=...yolov8n_pp.rpk`
- `imx500 on-sensor infer every frame`
- `detector backend: imx500`
- `SEARCH ...` when no cat, then `tracking` / `LOCKED` when centred

**Bench test without search sweep:**

```bash
python cat_track.py --preview-web --no-search
```

**Auto pump** (only after aiming is trusted):

```bash
python cat_track.py --preview-web --fire
```

Stop with **Ctrl+C** (pump should release on exit).

---

### Step 10 — Troubleshooting (Pi 4 + AI Camera)

| Symptom | What to try |
|--------|-------------|
| `No module named 'picamera2'` | Venv must be `--system-site-packages`; reinstall apt `python3-picamera2` |
| `IMX500` / model not found | `sudo apt install imx500-all`; check path `ls /usr/share/imx500-models/` |
| Long hang on first camera open | Wait for IMX500 firmware cache; watch console progress |
| No `40` on `i2cdetect` | Enable I2C, wiring, PCA9685 power |
| Blue/wrong preview colours | Tune `swap_rb` in ini (`0` or `1`) |
| No cat boxes | Lower `det_conf` slightly; confirm demo script sees objects |
| Relay wrong polarity | Toggle `relay_active_high` in ini |
| Servo jitter / Pi resets | Servo power on PCA9685 V+, not Pi 5 V pin; add cap near driver |

Verbose:

```bash
python cat_track.py --preview-web -v
```

---

## Phase 1 only (Pi 3 / no camera yet)

If you are **not** using the camera yet, you only need through **Step 2**, **Step 4**, **Step 5** (omit imx500 if you want), and **Step 7**.

### Minimal apt for Phase 1

```bash
sudo apt install -y python3-venv python3-pip python3-dev i2c-tools
```

### Venv (no system packages required for servos only)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Then section **Step 7** above.

---

## SSH cheat sheet

```bash
ssh YOUR_USER@PI_IP
cd ~/maxwell-repellant/cat-deterrent
source .venv/bin/activate
python cat_track.py --preview-web
```

---

## Docs map

| Doc | Purpose |
|-----|---------|
| [VISION.md](VISION.md) | Camera, IMX500, `cat_watch` |
| [TRACKING.md](TRACKING.md) | PID aim, search, `cat_track` |
| [CONFIG.md](CONFIG.md) | All ini sections |
| [README.md](README.md) | Project overview |