<p align="center"><img src="brand/MARS_logo_256.png" width="170" alt="TeamMARS logo"></p>

<h1 align="center">TeamMARS</h1>
<p align="center"><b>Mechatronics and Robotics Society · Thapar Institute of Engineering and Technology, Patiala</b><br>
Ground-station software for <b>Garud</b>, our drone for the <b>International Space Drone Challenge (ISDC) 2026</b>.</p>

<p align="center">
<a href="https://github.com/prashaantsharma07/ISDC-27/releases/latest"><b>⬇ Download v3.0 (Linux AppImage)</b></a>
</p>

<p align="center">
<img src="brand/telemetry_icon.png" width="90" alt="Telemetry icon">&nbsp;&nbsp;&nbsp;&nbsp;
<img src="brand/vision_icon.png" width="90" alt="Vision (YOLO) icon">
</p>

<p align="center"><b>Telemetry</b>: a pilot-first ground control station &nbsp;·&nbsp; <b>Vision (YOLO)</b>: live AI on the drone camera</p>

![Telemetry v3.0 connected to the drone, both camera panels live, Vision (YOLO) boxes in panel 2](docs/images/after_connected_cameras.jpg)

---

## In one minute

A stock ground station was built to fly missions, not to run a 15-minute competition round with two FPV cameras,
a payload drop, a cleaning pass and an object hunt. So we rebuilt the ground station around our pilot and our mission:

- 🛩️ **One screen instead of three.** Map, attitude, telemetry **and both FPV feeds** in one window. No second monitor to glance at.
- 🎯 **Every flight control in the same spot, every flight.** Takeoff / Land / RTL / Pause sit in one centred row above the status bar.
- 🤖 **AI spotting on the camera.** YOLO marks objects on the live video at **~18.6 fps on a laptop CPU**, no GPU needed.
- 🛡️ **Zero risk to the flight logic.** We changed only the interface. MAVLink, flight modes, parameters and safety checks are QGroundControl's own.
- 🎨 **Built to be read at a glance.** A black, purple and snow-white look with the safety colours (green / yellow / red) untouched.

---

## Why we built it: the ISDC challenge

ISDC 2026 gives each team a short operating window (15 minutes) to fly real tasks with a manually piloted drone:
deliver a payload with our servo jaw, blow Martian-analogue dust off a rover's solar panels without touching them,
log atmospheric data from our ESP32 sensor pod, and find and identify items on the surface.
Garud is a ZD550 quad (~2 kg, Pixhawk 6C Pro, ArduCopter) with **two FPV cameras on separate 5.8 GHz channels**
and a **433 MHz MAVLink telemetry radio**.

That creates very specific problems for the ground crew, and each feature below answers one of them:

| ISDC problem | What Telemetry / Vision does about it |
|---|---|
| Two FPV feeds normally mean **two extra monitors**, and the crew splits attention three ways | **Two camera panels inside the ground station.** USB capture adapters plug straight in (FPV receiver → HDMI/AV grabber → USB) |
| Finding small surface items from the air is slow by eye | **Vision (YOLO)** boxes and labels objects live in panel 2, while panel 1 stays the clean raw feed |
| The clock is running; the pilot can't hunt for buttons | **Takeoff / Land / RTL / Pause** in one fixed row; pop-ups open right where you clicked |
| Manual flight only: the pilot's eyes must stay on attitude and height | Attitude + compass at eye level on the left, height/speed/time centred on top |
| A frozen screen mid-flight is not an option | AI runs in **its own process**; if it stalls, telemetry, map and controls don't notice |
| Safety rules: failsafes, geofence, kill switch | Flight logic is untouched, and our parameter tooling fixed three unsafe values (see below) |

---

## Telemetry vs stock QGroundControl

| | Stock QGroundControl 5.1.5 | **Telemetry v3.0** |
|---|---|---|
| **Where your eyes go** | Instruments bottom-right, actions top-left, status top. Your gaze zig-zags | **Symmetric cockpit**: attitude + compass on the left at eye level, numbers centred on top, controls centred at the bottom |
| **Takeoff / Land / RTL / Pause** | Vertical strip in the top-left corner | **Centred row right above the status bar**: one short reach, same spot every flight |
| **Status bar** | Top | **Bottom**, like a car dashboard. Battery, GPS, flight modes and the menu open **upward** from where you clicked |
| **Live video** | One picture-in-picture | **Two camera panels, each half the screen height**: network streams (RTSP / UDP / HTTP) or **USB capture** (FPV receivers, HDMI grabbers), with fill/fit, flip, mirror, swap and 3 widths, all remembered |
| **Two USB grabbers at once** | Not supported | Both run at **1280×720 @ 60 fps** next to the drone link (auto-capped so two grabbers fit on one USB 2.0 bus) |
| **AI on the camera** | None | **Vision (YOLO)** object detection or OpenCV motion/edges, live in panel 2 |
| **Map space** | Panels can cover the vehicle | Every panel reports its size; the map keeps the vehicle in the clear space between them |
| **Camera robustness** | — | Panels auto-reconnect every 3 s, only count as live when frames arrive, and warn if both panels point at the same device |
| **Look** | Flat grey | **Black, purple and snow white** glass panels, drawn with gradients and no blur, so **no FPS cost** |
| **Safety colours** | Green / yellow / red | **Untouched**. "Disconnected" is near-black, so it can never be mistaken for green "Ready to fly" |
| **Flight logic, MAVLink, parameters** | — | **Identical.** We changed only the interface |

### Before → after

| Stock layout | Telemetry v3.0 |
|---|---|
| ![before](docs/images/before_stock_layout.jpg) | ![after](docs/images/after_connected_cameras.jpg) |

| Flight modes open upward from the status bar | Takeoff: confirm in the bar, altitude slider on the right |
|---|---|
| ![modes](docs/images/after_mode_menu_opens_up.jpg) | ![takeoff](docs/images/after_takeoff_confirm.jpg) |

---

## Vision (YOLO)

<p align="center"><img src="docs/images/vision_yolo.jpg" width="420" alt="Vision (YOLO) overlay: 1 bus and 3 people found"><br>
<i>Vision (YOLO) as streamed to camera panel 2: 1 bus + 3 people found, 14 fps while the whole ground station ran on the same laptop</i></p>

- **YOLO11n object detection: 27 ms per frame, ~18.6 fps** on a laptop CPU (Intel i7-10750H). No GPU needed.
- Four modes: `yolo` (80 object classes), `motion` (boxes around anything moving), `edges` and `none` (pass-through).
- Reads any source: RTSP, UDP, HTTP, a USB capture adapter or a video file. With no arguments it **uses Camera 1's URL from Telemetry**.
- Serves the annotated picture on `http://127.0.0.1:8090/stream.mjpg`, which is camera panel 2's default, so it just appears.
- Always shows the **newest** frame (old frames are dropped), so the AI view never builds up lag.
- Runs in **its own process** on purpose: heavy AI can never freeze the map or telemetry.

---

## Measured, not guessed

All on the team laptop (Intel i7-10750H, CPU only):

| What | Result |
|---|---|
| YOLO11n detection | **27 ms / frame, ~18.6 fps** |
| Whole Telemetry app with both camera feeds live | **~30 % of one CPU core** |
| Two USB capture adapters at once | **1280×720 @ 60 fps each**, alongside the drone link |
| Glass UI cost | **None measurable**: no live blur, just gradients |

---

## Safer parameters, too

The parameter list we were handed was checked against ArduCopter's own metadata. Three values were unsafe and are fixed in
[`params/param_list_safe.param`](params/param_list_safe.param):

| Parameter | Was | Now | Why |
|---|---|---|---|
| `BATT_FS_LOW_ACT` | 0 (nothing) | **2 (RTL)** | At low battery the drone now comes home instead of carrying on |
| `BATT_ARM_VOLT` | 13.2 V | **14.8 V** | No arming on a nearly flat 4S pack |
| `FENCE_ALT_MAX` | 7 m | **20 m** | Was below the RTL altitude (15 m), so RTL would have climbed straight into the fence |

[`params/tools/param_sync.py`](params/tools/param_sync.py) writes them safely: it checks the drone is **disarmed**, backs up every
parameter first, writes only the names you list, and reads each one back to verify. Calibration values are never touched.

---

## Download & run

**➡ [Latest release](https://github.com/prashaantsharma07/ISDC-27/releases/latest)**: Linux x86_64, Ubuntu 24.04 or newer.

| App | File | Based on |
|---|---|---|
| **Telemetry** | `Telemetry_3.0_x86_64.AppImage` | QGroundControl 5.1.5 |
| **Vision (YOLO)** | [`vision/`](vision/) (Python) | Ultralytics YOLO11, OpenCV |

Download → right-click → Properties → Permissions → *Allow executing file as program* → double-click.
Details: [`share/HOW_TO_RUN.txt`](share/HOW_TO_RUN.txt).

### Cameras in 20 seconds
1. Press **Cameras** in the bottom strip → two panels appear on the right.
2. Hover a panel → **USB** to pick a capture adapter, or **URL** → paste a stream (e.g. `rtsp://192.168.144.25:8554/main.264`) → Enter.
3. Hover again for **Fill/Fit / Flip / Mirror / Swap / Size**. Double-click to widen.
4. Want AI? Run `vision/setup.sh` once, then `vision/run_vision.sh`; panel 2 shows the detections.

### No drone? Test anyway
[`devtools/fake_vehicle.py`](devtools/fake_vehicle.py) is a pretend ArduCopter (heartbeat, attitude, GPS, battery, real parameters),
so the whole UI can be practised on the ground. The screenshots above were taken with it.

---

## What's new in v3.0

- Apps renamed to **Telemetry** and **Vision (YOLO)**: short, clear names.
- New TeamMARS logo and app icons.
- New look: **black, purple and snow white**, in both the app and the Vision overlay.
- Focused on the two apps the crew uses in flight; the PID tuner and the separate object-detection app were retired.

---

## What is in this repo

| Folder | Contents |
|---|---|
| [`telemetry/qgc/`](telemetry/qgc/) | Only the QGroundControl files we changed or added |
| [`vision/`](vision/) | Vision (YOLO / OpenCV) |
| [`devtools/`](devtools/) | Simulated ArduCopter for testing the UI without a drone |
| [`params/`](params/) | Garud's parameter lists and the safe sync tool |
| [`brand/`](brand/) | TeamMARS logo and app icons |
| [`SETUP_LOG.md`](SETUP_LOG.md) | Every step, in order |

The commit history follows the work step by step; the first commit for each upstream file adds the untouched
original, so every diff shows exactly what we changed (`git log --reverse -p`).

## Rebuild from source

```bash
APPIMAGE=1 telemetry/build.sh   # build Telemetry (+ AppImage)
vision/setup.sh                 # Vision (YOLO)
./install_launchers.sh          # app-menu launchers
```

## Credits and licence

- [QGroundControl](https://github.com/mavlink/qgroundcontrol): Dronecode / QGroundControl developers (GPL-3.0 option of its dual licence)
- [Ultralytics YOLO](https://github.com/ultralytics/ultralytics) (AGPL-3.0) and [OpenCV](https://opencv.org) (Apache-2.0), used by Vision

Our changes are released under GPL-3.0; see [`LICENSE`](LICENSE).

<p align="center"><b>Built with ❤️ by TeamMARS, TIET, for ISDC 2026.</b></p>
