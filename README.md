<p align="center"><img src="brand/MARS_logo_256.png" width="160" alt="TeamMARS logo"></p>

<h1 align="center">TeamMARS</h1>
<p align="center"><b>Our drone ground-station apps for ISDC-27: Telemetry and Vision (YOLO).</b></p>

<p align="center">
<a href="https://github.com/prashaantsharma07/ISDC-27/releases/latest"><b>⬇ Download v3.0 (Linux AppImage)</b></a>
</p>

## Our apps

| | App | What it does |
|---|---|---|
| <img src="brand/telemetry_icon.png" width="64"> | **Telemetry** | Pilot-first ground control station for ArduPilot drones: live telemetry, map, flight modes, takeoff/land/RTL, two live camera panels. Based on QGroundControl 5.1.5. |
| <img src="brand/vision_icon.png" width="64"> | **Vision (YOLO)** | AI on the drone camera: YOLO object detection or OpenCV motion/edges, shown live in Telemetry's camera panel 2. |

## Features

### Telemetry
- **Pilot-first cockpit layout**: attitude + compass on the left at eye level, numbers centred on top, controls centred at the bottom.
- **Takeoff / Land / RTL / Pause** in one centred row right above the status bar, same spot every flight.
- **Status bar at the bottom**, like a car dashboard; battery, GPS, flight modes and the menu open **upward** from where you click.
- **Two camera panels**, each half the screen height: network streams (RTSP/UDP/HTTP) or USB capture (FPV receivers / HDMI grabbers), with fill/fit, flip, mirror, swap and 3 widths. All remembered.
- **Map stays clear**: the map keeps the vehicle in the free space between panels.
- **New look in v3.0**: black, purple and snow white. Safety colours (green/yellow/red) are untouched.
- **Flight logic, MAVLink and parameters are identical** to QGroundControl. Only the interface changed.

### Vision (YOLO)
- **YOLO11n object detection: 27 ms per frame, ~18.6 fps** on a laptop CPU (Intel i7-10750H).
- Other modes: OpenCV **motion** boxes, **edges**, or pass-through.
- Reads any camera stream (RTSP / UDP / HTTP / USB / file) and serves the annotated picture to camera panel 2.
- Runs in its **own process**: if it stalls or you close it, telemetry, map and controls keep running.

![Telemetry connected, both camera panels live](docs/images/after_connected_cameras.jpg)

<p align="center"><img src="docs/images/vision_yolo.jpg" width="360" alt="Vision (YOLO) overlay"><br><i>Vision (YOLO) overlay as streamed to camera panel 2</i></p>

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

## What is in this repo

| Folder | Contents |
|---|---|
| [`telemetry/qgc/`](telemetry/qgc/) | Only the QGroundControl files we changed or added |
| [`vision/`](vision/) | Vision (YOLO / OpenCV) |
| [`devtools/`](devtools/) | Simulated ArduCopter for testing the UI without a drone |
| [`params/`](params/) | Our drone's parameter lists and the safe sync tool |
| [`brand/`](brand/) | TeamMARS logo and app icons |
| [`SETUP_LOG.md`](SETUP_LOG.md) | Every step, in order |

## Rebuild from source

```bash
APPIMAGE=1 telemetry/build.sh   # build Telemetry (+ AppImage)
vision/setup.sh                 # Vision (YOLO)
./install_launchers.sh          # app-menu launchers
```

## Credits and licence

- [QGroundControl](https://github.com/mavlink/qgroundcontrol): Dronecode / QGroundControl developers (GPL-3.0 option of its dual licence)
- [Ultralytics YOLO](https://github.com/ultralytics/ultralytics) (AGPL-3.0) and [OpenCV](https://opencv.org) (Apache-2.0), used by Vision

Our changes are released under GPL-3.0; see [`LICENSE`](LICENSE). Built by **TeamMARS** for ISDC-27.
