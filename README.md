<p align="center"><img src="brand/MARS_logo_256.png" width="170" alt="TeamMARS logo"></p>

<h1 align="center">TeamMARS</h1>
<p align="center"><b>Mechatronics and Robotics Society · Thapar Institute of Engineering and Technology, Patiala</b><br>
Ground-station software for <b>Garud 2.0</b>, our drone for the <b>International Space Drone Challenge (ISDC)</b>.</p>

<p align="center">
<img src="brand/telemetry_icon.png" width="80" alt="Telemetry icon">&nbsp;&nbsp;&nbsp;
<img src="brand/vision_icon.png" width="80" alt="Vision (YOLO) icon">&nbsp;&nbsp;&nbsp;
<img src="brand/MARS_logo_128.png" width="80" alt="Ground Station icon">
</p>

<p align="center"><b>Telemetry</b>: pilot-first ground control &nbsp;·&nbsp; <b>Vision (YOLO)</b>: cameras + AI, full screen, on every laptop &nbsp;·&nbsp; <b>Ground Station</b>: the four-laptop crew setup</p>

![Telemetry v3.0 connected to the drone, both camera panels live, Vision (YOLO) boxes in panel 2](docs/images/after_connected_cameras.jpg)

> **Looking for the previous version?** The apps exactly as they were before this update (Vision as a
> terminal program, the ground station with its rehearsal demo and fake drone, `devtools/fake_vehicle.py`)
> are kept on the [`old-version`](https://github.com/prashaantsharma07/ISDC-27/tree/old-version) branch.

---

## Contents

1. [The three apps in one minute](#the-three-apps-in-one-minute)
2. [Install on a laptop (one command)](#install-on-a-laptop-one-command)
3. [Telemetry](#telemetry)
4. [Vision (YOLO)](#vision-yolo)
5. [Ground Station](#ground-station)
6. [No telemetry? Troubleshooting](#no-telemetry-troubleshooting)
7. [Safer parameters](#safer-parameters)
8. [What changed in this version](#what-changed-in-this-version)
9. [What is in this repo](#what-is-in-this-repo)
10. [Rebuild from source, credits, licence](#rebuild-from-source)

---

## The three apps in one minute

ISDC gives each team a 15-minute window to fly real tasks with a manually piloted drone: deliver a payload
with the servo jaw, blow Martian-analogue dust off a rover's solar panels without touching them, log
atmospheric data from the sensor pod, and find and identify items on the surface. Garud is a ZD550 quad
(~2 kg, Pixhawk 6C Pro, ArduCopter) with **two FPV cameras on separate 5.8 GHz channels** and a
**433 MHz MAVLink telemetry radio**. Each app answers part of that:

| App | What it is | Who uses it |
|---|---|---|
| **Telemetry** | Our QGroundControl 5.1.5 with a pilot-first layout and two camera panels. Flight logic untouched. | The pilot |
| **Vision (YOLO)** | Pick any camera on the laptop, watch it **full screen at up to 30 fps** with YOLO / OpenCV, colour presets, flips and instant screenshots, **from any laptop on the same network** | Anyone on the crew |
| **Ground Station** | One menu to make this laptop the **Pilot**, **Mission**, **Front camera** or **Down camera** station of the four-laptop setup | Each crew laptop |

All three are icons on the Ubuntu dock. None of them changes anything on the drone unless you press a
button that says so (Upload, slide to confirm, Takeoff…).

---

## Install on a laptop (one command)

Ubuntu 24.04 (x86_64), online, once:

```bash
curl -fsSL https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install_apps.sh -o ~/install_apps.sh
bash ~/install_apps.sh ~/ISDC-27
```

[`install_apps.sh`](install_apps.sh) does all of this and is **safe to run again** (that is also how you update):

1. clones this repo to `~/ISDC-27` (or pulls `main` if it is already there), then carries on with the copy
   of itself that came with the code, so an old downloaded copy can never run stale steps;
2. **Telemetry**: download the v3.0 AppImage, checks its SHA-256, unpacks it to `~/TeamMARS/Telemetry_3.0`
   and works around a packaging bug in that release (see [Known issues](#known-issues));
3. **Vision**: installs its Python environment (CPU PyTorch, Ultralytics, OpenCV, ~1.6 GB) and the YOLO model
   so it works offline; Vision runs straight from the repo, so `git pull` updates it;
4. **Ground Station**: `ground_station/setup.sh all`: packages for every role (PyTorch with CUDA if it finds
   an NVIDIA GPU), AI models and offline map tiles; no start-at-login, you choose the role from the menu;
5. writes the three launchers and pins them to the dock; removes old launchers (`teammars-*`) from the dock;
6. opens port 8090 if the Ubuntu firewall is switched on, so other laptops can watch Vision.

Your settings (camera URLs, map markers, flight data) are kept.

To update later: `git -C ~/ISDC-27 pull` is enough for Vision and Ground Station; run the installer again
after an update that changes packages.

### Windows 11 and macOS

The same apps run natively on Windows and macOS through a small platform layer (`teammars_platform/`),
so a crew can mix Ubuntu, Windows and Mac laptops on one wired LAN. Online, once:

**Windows 11** (PowerShell, not as admin; it asks once for the firewall):

```powershell
irm https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install.ps1 | iex
```

**macOS** (Terminal):

```bash
curl -fsSL https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install.sh | bash
```

Both install git and [uv](https://docs.astral.sh/uv/) if missing, clone to `~/ISDC-27`, set up Vision and
the Ground Station, install the Telemetry build for that OS from the newest `telemetry-v*` release (if one
exists), and add a **TeamMARS** icon (Start menu / ~/Applications) that opens the launcher: a page at
http://localhost:8000 where you pick this laptop's role, start and stop apps, read their logs and see the
laptop check. On an NVIDIA Windows laptop, set `$env:TEAMMARS_ROLE="front"` (or `down`) first so the
CUDA build of PyTorch is used.

The same commands work everywhere (`teammars.cmd` on Windows, `./teammars` on macOS/Linux):

| Command | What it does |
|---|---|
| `teammars check` | OS, cameras, radio, IP addresses, ports, installed apps |
| `teammars launcher` | the web menu at http://localhost:8000 |
| `teammars run pilot` / `stop pilot` / `status` | start, stop and watch any app in `teammars.toml` |
| `teammars install all [--role front]` | (re)install the Python environments |
| `teammars firewall` | let the other laptops reach this one (admin) |

Hardware: the 433 MHz radio is a COM port on Windows and `/dev/cu.usbserial-*` on macOS, and is found
automatically (CH340 radios need the WCH driver on Windows). USB capture cards are standard UVC devices
on all three systems; macOS asks once for Camera access. Docker is optional and only useful for the
Mission role on Windows/macOS (no USB pass-through there): see [`docker/`](docker/docker-compose.yml).
Adding an app or role means one entry in [`teammars.toml`](teammars.toml); see [CONTRIBUTING.md](CONTRIBUTING.md).

**Full guide:** [docs/MULTIPLATFORM.md](docs/MULTIPLATFORM.md): how it works, setup per OS and per role,
everyday commands, what to do when a feature is added, releasing Telemetry, troubleshooting.

---

## Telemetry

A pilot-first ground control station: our modified **QGroundControl 5.1.5**. We changed only the interface;
MAVLink, flight modes, parameters and safety checks are QGroundControl's own.

| | Stock QGroundControl 5.1.5 | **Telemetry v3.0** |
|---|---|---|
| **Where your eyes go** | Instruments bottom-right, actions top-left, status top. Your gaze zig-zags | **Symmetric cockpit**: attitude + compass on the left at eye level, numbers centred on top, controls centred at the bottom |
| **Takeoff / Land / RTL / Pause** | Vertical strip in the top-left corner | **Centred row right above the status bar**: one short reach, same spot every flight |
| **Status bar** | Top | **Bottom**, like a car dashboard. Battery, GPS, flight modes and the menu open **upward** from where you clicked |
| **Live video** | One picture-in-picture | **Two camera panels**: network streams (RTSP / UDP / HTTP) or **USB capture** (FPV receivers, HDMI grabbers), with fill/fit, flip, mirror, swap and 3 widths, all remembered |
| **Two USB grabbers at once** | Not supported | Both at **1280×720 @ 60 fps** next to the drone link |
| **AI on the camera** | None | Panel 2 shows **Vision (YOLO)** by default (`http://127.0.0.1:8090/stream.mjpg`) |
| **Map space** | Panels can cover the vehicle | The map keeps the vehicle in the clear space between panels |
| **Look** | Flat grey | **Black, purple and snow white**, no blur, so **no FPS cost**. Safety colours (green / yellow / red) untouched |

| Stock layout | Telemetry v3.0 |
|---|---|
| ![before](docs/images/before_stock_layout.jpg) | ![after](docs/images/after_connected_cameras.jpg) |

| Flight modes open upward from the status bar | Takeoff: confirm in the bar, altitude slider on the right |
|---|---|
| ![modes](docs/images/after_mode_menu_opens_up.jpg) | ![takeoff](docs/images/after_takeoff_confirm.jpg) |

**Cameras in 20 seconds:** press **Cameras** in the bottom strip → hover a panel → **USB** (pick a capture
adapter) or **URL** (paste e.g. `rtsp://192.168.144.25:8554/main.264`) → Enter. Hover again for
Fill/Fit / Flip / Mirror / Swap / Size.

**Telemetry with the Ground Station on the same laptop:** the Ground Station's Pilot role must own the radio and
passes everything on to Telemetry over UDP 14550. In Telemetry turn **off** serial auto-connect
(**Application Settings → Comm Links**: "SiK Radio", "Pixhawk", "USB" off, "UDP" on). Two programs reading the
same radio each get half the data and both show nothing useful.

---

## Vision (YOLO)

<p align="center"><img src="docs/images/vision_yolo.jpg" width="420" alt="Vision (YOLO): 1 bus and 3 people found"></p>

Click the **Vision (YOLO)** icon: no terminal, the browser opens the **camera picker**.

1. **Pick a camera.** Every camera on this laptop is listed with a live thumbnail (webcam, USB capture card of
   an FPV receiver, HDMI grabber), plus a box for a network stream (RTSP / UDP / HTTP; Telemetry's Camera 1
   URL is filled in for you). Start it **with YOLO** or **camera only**. Several cameras can run at once.
2. **Watch it full screen.** Each camera has its own page, e.g. `http://<laptop-IP>:8090/cam/video2`. Any laptop
   on the same network can open it (the picker shows the address); many viewers per camera are fine.
3. **Control it from the side panel.** It slides in from the right and **shrinks the picture instead of
   covering it** (`Tab` hides it):

| Control | Key | What it does | Applies to |
|---|---|---|---|
| Screenshot | `S` | Full-resolution frame straight from the camera, with your colour and flips, downloaded instantly. The video keeps running | you |
| AI: YOLO / Motion / Edges / Off | `A` | YOLO11n objects (80 classes), moving things or edge view (OpenCV), or camera only | everyone on this camera |
| Colour (LUT) + strength | | Natural, Punchy, Lift shadows, Cut haze, Mars dust, Warm, Cool, Night green, Mono contrast; done by the browser's GPU | you |
| Mirror / Upside down | `H` / `V` | flips the picture | you |
| Size: Full / 1080 / 720 / 480 / 360 | | less to send and decode, for slow Wi-Fi or a weak laptop | everyone on this camera |
| Full screen | `F` or double-click | | you |
| Info | `I` | fps, resolution, AI time, detections, viewers | you |

**Why the video stays at 30 fps with AI on.** Video and AI run on separate threads. The stream follows the
camera (up to 30 fps) and draws the newest boxes the detector has finished. A slow detector makes the boxes trail
by a frame or two; it never slows the picture. Measured: **30 fps out with a detector taking 60 ms per frame**
(YOLO11n takes ~27-29 ms on the team laptop's CPU). A camera that only delivers 15 fps (webcams in dim light)
still gives 15.

**Who can do what.** Starting, stopping and quitting cameras only works on the laptop that runs Vision.
Viewers on other laptops can change AI mode and size. There is no password: anyone on the same network can watch.

Details and command-line use: [`vision/README.md`](vision/README.md). Log when started from the dock:
`~/.cache/teammars-vision.log`.

---

## Ground Station

The crew setup for competition day: four laptops on a wired switch, one job each, fully offline.

| Role | Runs | Plugged in |
|---|---|---|
| **Pilot** | telemetry hub + pilot screen (altitude in ft/cm with the 25 ft limit, warnings, prearm messages, yaw from takeoff, distance home, battery, mode, GPS, map) | 433 MHz telemetry radio |
| **Mission** | sensor readings log, map with takeoff + markers, down camera in a corner, object names for the presentation | nothing |
| **Front camera** | denoise, red boxes, obstacle warning, recording | capture card of the front receiver |
| **Down camera** | denoise, red boxes, height in cm, object names (YOLO-World), recording | capture card of the down receiver |

Every screen shows whether the other laptops, the telemetry link and both camera feeds are alive. It never sends
the drone anywhere: markers are only pins on the map (ISDC: no autonomous flight).

**Using it.** Click the **Ground Station** icon. A menu asks what this laptop should run: **Pilot**, **Mission**,
**Front camera** or **Down camera**. Pick one and it starts with the real `config.json`. Pilot and Mission open
their screen in the browser; the camera roles open a camera window.

- Click the icon again (or right-click → **Stop ground station**) to stop it or reopen its screen.
- **Closing a camera window stops that camera role.** It is not restarted.
- If the program crashes or hangs, it restarts itself within ~2 s.
- **One role per laptop at a time**: in `config.json` Pilot and Mission share port 8080, and the camera roles
  share 8090 with Vision. Starting a camera role while Vision runs asks before quitting Vision.

**Settings** are in [`ground_station/config.json`](ground_station/config.json), one file for all four laptops:
laptop IPs, camera device numbers (`"device": 0` = first camera; a video file path also works for testing),
radio port (`"auto"` finds it), `battery_cells` (Garud: 4), and `map.start` (map view before the first GPS fix).

Everything else (network setup, each screen, cameras, post-flight video with flight data, the competition-day
checklist, the ESP32 sensor sketch): [`ground_station/README.md`](ground_station/README.md).

---

## No telemetry? Troubleshooting

The red warning on the pilot screen now says **why**, for example
`TELEMETRY LOST: QGroundControl also has /dev/ttyUSB0 open: close it, or turn off its serial auto-connect`.

| Message | Fix |
|---|---|
| no radio found | Plug in the 433 MHz USB radio. With no radio, the Pixhawk's own USB cable is used instead |
| *program* also has *port* open | Close it, or turn off its serial auto-connect (Telemetry gets the data over UDP 14550) |
| garbled data | Wrong baud rate: `telemetry.baud` must match ArduPilot `SERIAL1_BAUD` (57 = 57600) |
| heartbeat from system N | Set `telemetry.autopilot_sysid` in `config.json` to the drone's `SYSID_THISMAV` |
| no data | Drone powered? Both radios paired (LEDs solid green)? |

**Test the link on its own** (stop the Pilot role and close Telemetry first; only one program can read the port):

```bash
cd ~/ISDC-27/ground_station && .venv/bin/python tools/link_test.py
```

It lists the serial ports, listens for 8 s and prints what arrives (heartbeats, system ID, mode, position,
battery, sensor values) with a verdict.

**Values that look wrong but are correct indoors:** `NO GPS FIX` / `0 sat` and `EKF NOT OK` (no sky), a negative
altitude after the drone has been powered a long time (barometer drift; it zeroes at arming), and the other three
laptops shown `DOWN` when only one laptop is running.

**Battery %** is the lower of the flight controller's estimate and a LiPo voltage estimate. The flight controller
counts down from 100 % at power-on using the current sensor; if the current reads 0 A it stays at 100 % on an
empty pack. If you see `0.0 A` in flight, check the power module (`BATT_MONITOR`, `BATT_CURR_PIN`,
`BATT_AMP_PERVLT`): until then, mAh-based failsafes cannot be trusted.

---

## Safer parameters

The parameter list we were handed was checked against ArduCopter's own metadata. Three values were unsafe and are
fixed in [`params/param_list_safe.param`](params/param_list_safe.param):

| Parameter | Was | Now | Why |
|---|---|---|---|
| `BATT_FS_LOW_ACT` | 0 (nothing) | **2 (RTL)** | At low battery the drone now comes home instead of carrying on |
| `BATT_ARM_VOLT` | 13.2 V | **14.8 V** | No arming on a nearly flat 4S pack |
| `FENCE_ALT_MAX` | 7 m | **20 m** | Was below the RTL altitude (15 m), so RTL would have climbed straight into the fence |

[`params/tools/param_sync.py`](params/tools/param_sync.py) writes them safely: it checks the drone is **disarmed**,
backs up every parameter first, writes only the names you list, and reads each one back to verify. Calibration
values are never touched.

---

## What changed in this version

Compared with the [`old-version`](https://github.com/prashaantsharma07/ISDC-27/tree/old-version) branch:

**Vision (YOLO)**
- Was a terminal program on one camera with no way to choose which; now a **camera picker** in the browser and a
  **full-screen viewer** per camera, reachable from every laptop on the network.
- Video and AI decoupled: **30 fps video** whatever the AI costs (was ~20 fps, capped by YOLO).
- New: colour presets (LUTs), flips, instant full-resolution screenshots, picture size, AI on/off per camera,
  several cameras at once. No terminal window.

**Ground Station**
- New dock icon with a **role menu** (Pilot / Mission / Front / Down), running the real `config.json`.
- **Closing a camera window stops it** (before, it reopened itself and could not be closed).
- **Removed the demo**: fake drone (`gs/sim.py`, `gs.py sim-drone`), simulated cameras, `config_local.json`, the
  rehearsal page. `devtools/fake_vehicle.py` is removed too.
- Pilot screen **says why telemetry is missing**; new `tools/link_test.py`; the Pixhawk's USB is used when no
  radio is plugged in.
- **Battery %** no longer stuck at 100 % when the current sensor reads 0 A.
- The **map** opens on the practice field instead of a grey, zoomed-out view before the first GPS fix.

**Install**
- [`install_apps.sh`](install_apps.sh): one command for all three apps and their dock icons; keeps settings;
  safe to re-run.

### Known issues

- **Telemetry v3.0 AppImage:** its start script runs the first executable it finds inside, which can be a settings
  file (`qt.conf`, so it fails to start) or a leftover v2.2 program packed into the release by mistake.
  `install_apps.sh` unpacks the AppImage and removes both, so the dock icon starts the real v3.0. Running the
  downloaded AppImage directly is affected until a clean v3.1 is built (`APPIMAGE=1 telemetry/build.sh` from a
  clean build folder).
- On a 57600-baud radio Garud's streams use most of the link (~7 % garbled packets measured on the bench). If the
  pilot screen flickers between `NO HEARTBEAT` and normal, lower the stream rates (`SR1_*`) on the drone.

---

## What is in this repo

| Path | Contents |
|---|---|
| [`install_apps.sh`](install_apps.sh) | Install / update all three apps on a laptop |
| [`telemetry/qgc/`](telemetry/qgc/) | Only the QGroundControl files we changed or added |
| [`vision/`](vision/) | Vision (YOLO): `teammars_vision.py` (camera server), `web/` (picker + viewer) |
| [`ground_station/`](ground_station/) | The four-laptop ground station: `run_gs.sh` (role menu), `gs.py`, `gs/`, `web/`, `config.json`, `docs/`, `tools/` |
| [`params/`](params/) | Garud's parameter lists and the safe sync tool |
| [`brand/`](brand/) | TeamMARS logo and app icons |
| [`share/HOW_TO_RUN.txt`](share/HOW_TO_RUN.txt) | Running the Telemetry AppImage by hand |
| [`SETUP_LOG.md`](SETUP_LOG.md) | Every step of the Telemetry build, in order |

**Branches:** `main` is this version. [`old-version`](https://github.com/prashaantsharma07/ISDC-27/tree/old-version)
is the state before it, kept unchanged.

## Rebuild from source

```bash
APPIMAGE=1 telemetry/build.sh   # build Telemetry (+ AppImage); needs the Qt toolchain in SETUP_LOG.md
vision/setup.sh                 # Vision (YOLO) packages + model
ground_station/setup.sh all     # Ground Station packages for every role
```

## Credits and licence

- [QGroundControl](https://github.com/mavlink/qgroundcontrol): Dronecode / QGroundControl developers (GPL-3.0 option of its dual licence)
- [Ultralytics YOLO](https://github.com/ultralytics/ultralytics) (AGPL-3.0) and [OpenCV](https://opencv.org) (Apache-2.0), used by Vision and the Ground Station
- [Leaflet](https://leafletjs.com) (BSD-2-Clause) for the offline maps

Our changes are released under GPL-3.0; see [`LICENSE`](LICENSE).
