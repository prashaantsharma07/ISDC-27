<p align="center"><img src="brand/MARS_logo_256.png" width="150" alt="TeamMARS logo"></p>

<h1 align="center">TeamMARS Ground Station Suite</h1>
<p align="center"><b>Mechatronics and Robotics Society · Thapar Institute of Engineering and Technology, Patiala</b><br>
The software our crew flies <b>Garud 2.0</b> with at the <b>International Space Drone Challenge (ISDC)</b>.</p>

<p align="center">
<img src="brand/telemetry_icon.png" width="72" alt="Telemetry icon">&nbsp;&nbsp;&nbsp;
<img src="brand/vision_icon.png" width="72" alt="Vision (YOLO) icon">&nbsp;&nbsp;&nbsp;
<img src="brand/MARS_logo_128.png" width="72" alt="Ground Station icon">
</p>
<p align="center"><b>Telemetry</b> · pilot-first ground control &nbsp;|&nbsp; <b>Vision (YOLO)</b> · every camera full screen on every laptop, AI on the feed, a live 3D flight view &nbsp;|&nbsp; <b>Ground Station</b> · the four-laptop crew setup</p>

<table>
<tr>
<td width="46%"><img src="docs/images/field_night_flight.jpg" alt="Garud flying at night over the crew, ground station laptops on the ground"></td>
<td>
<p><i>Fifteen minutes. One manually flown drone. Two FPV cameras, a 433 MHz telemetry radio, an offline venue, and no second chances.</i></p>
<p>Every feature in this repo exists because something went wrong in that window, or could have: a camera feed that froze, a radio that dropped out and never came back, a battery that said 100 % on an empty pack, a pilot flying blind with no way home.</p>
<p>So we built our own ground station around the crew and the mission, and tested it where it counts: in the field, at night, with Garud in the air.</p>
<p><b>Field test, night flight:</b> both FPV feeds live on the ground station, then Garud overhead.</p>
<p><img src="docs/media/field_test_night.gif" width="100%" alt="Night field test: both FPV feeds on the laptop, then the drone flying"><br>
<a href="docs/media/field_test_night.mp4">▶ Watch the full clip</a></p>
</td>
</tr>
</table>

---

## Contents

1. [The mission and what made it hard](#the-mission-and-what-made-it-hard)
2. [What we built, problem by problem](#what-we-built-problem-by-problem)
3. [Garud 2.0, the drone](#garud-20-the-drone)
4. [Install (Ubuntu, Windows, macOS)](#install)
5. [Telemetry](#telemetry)
6. [Vision (YOLO)](#vision-yolo)
7. [3D flight view: flying home blind](#3d-flight-view-flying-home-blind)
8. [Ground Station](#ground-station)
9. [When a link drops: reconnecting by design](#when-a-link-drops-reconnecting-by-design)
10. [Troubleshooting](#troubleshooting) · [Measured](#measured-not-guessed) · [Safer parameters](#safer-parameters)
11. [What is in this repo](#what-is-in-this-repo) · [Rebuild](#rebuild-from-source) · [The team](#the-team) · [Credits](#credits-and-licence)

---

## The mission and what made it hard

ISDC gives each team **one 15-minute window** to fly real tasks with a **manually piloted** drone: deliver a payload
with the servo jaw, blow Martian-analogue dust off a rover's solar panels without touching them, log atmospheric
data from the sensor pod, and find and identify items on the surface. No autonomous flight is allowed.

Garud is a ZD550 quad (~2 kg, Pixhawk 6C Pro, ArduCopter, 4S) with **two FPV cameras on separate 5.8 GHz
channels** and a **433 MHz MAVLink telemetry radio**. The venue is offline. On the bench and in the field we ran
into these problems:

| # | The problem | Why it hurts in the 15-minute window |
|---|---|---|
| 1 | Two FPV feeds meant **two extra monitors** next to the ground station | The crew splits attention three ways; the pilot looks away from the numbers |
| 2 | **FPV video drops** mid-flight (range, interference, a loose connector) | The pilot is **blind**, with no picture to fly home by |
| 3 | The **telemetry radio drops out** for a few seconds | The software **gave up** on the link and stayed dead, even after the radio came back |
| 4 | **USB capture cards freeze**: the device stays open but stops sending frames | The picture just stops, with no error and no recovery |
| 5 | **Two programs fought over the radio** (QGroundControl auto-connecting while the ground station read it) | Each got half the bytes: "no data" on one screen, garbage on the other |
| 6 | **Battery showed 100 %** on a pack at 3.07 V per cell | The current sensor read 0 A, so the flight controller never counted down |
| 7 | **AI slowed the video** to the detector's speed (~20 fps) | Laggy video is worse than no AI |
| 8 | Finding small items from the air by eye is slow | The clock keeps running |
| 9 | The crew's laptops run **Ubuntu, Windows and macOS** | One setup has to work on all of them |
| 10 | The venue has **no internet** | Maps, AI models and every page must work offline |
| 11 | The parameter list we were handed had **unsafe values** | Low battery did nothing; the fence was below the RTL height |

---

## What we built, problem by problem

| # | Our answer | Where |
|---|---|---|
| 1 | **Both FPV feeds inside the ground station** (two camera panels), and **any camera full screen on any laptop** over the LAN | Telemetry, Vision |
| 2 | **3D flight view**: the drone as a blue dot on the **satellite map**, in 2D, 3D (at its real height above the ground) or a free view, with its path, home and a **"turn left 40°, 32 m to home"** readout. Needs no camera | Vision → ✈ 3D flight |
| 3 | **Telemetry never gives up**: 3 s without a heartbeat → reopen the link every 3 s until the drone answers. The last values stay on screen, clearly marked LOST | Vision, Ground Station |
| 4 | **Camera watchdog**: 3 s without a new frame → the camera is reopened by itself. Plus a **↻ Reconnect camera** button (`R`) | Vision |
| 5 | The **Pilot role owns the radio** and hands the data to Telemetry over UDP; the warning **names the program** holding the port | Ground Station |
| 6 | **Battery % = the lower of** the flight controller's estimate and a 4S LiPo voltage curve | Ground Station |
| 7 | **Video and AI on separate threads**: 30 fps video whatever the detector costs; boxes trail by a frame at most | Vision |
| 8 | **YOLO11n** object detection live on the feed (OpenCV motion and edge modes too); **YOLO-World** names the competition items on the down camera | Vision, Ground Station |
| 9 | A small **platform layer** (`teammars_platform/`) and the `teammars` command: same apps, same commands on all three OSes | whole repo |
| 10 | Offline map tiles, models downloaded at install, the 3D view drawn without any web library | everywhere |
| 11 | Fixed values in `params/param_list_safe.param` and a sync tool that only writes to a **disarmed** drone | `params/` |

**Nothing here flies the drone.** No app changes anything on the drone unless you press a button that says so
(Upload, slide to confirm, Takeoff). Vision's telemetry link is **read-only**: it never sends heartbeats, so it
cannot hide a lost ground station from the autopilot's failsafe.

---

## Garud 2.0, the drone

<table>
<tr>
<td width="38%"><img src="docs/images/garud.jpg" alt="Garud 2.0 quadcopter in the lab"></td>
<td><img src="docs/images/garud_wiring.jpg" alt="Garud 2.0 wiring: Pixhawk 6C, GPS, radios, two FPV cameras and transmitters, receivers, sensor PCB, servo, power"></td>
</tr>
</table>

ZD550 quad, ~2 kg, **Pixhawk 6C Pro** running ArduCopter on a **4S LiPo**. Two FPV cameras (**B19** front, **Caddx Ratel**
down) on two **Zeus HGLRC** 5.8 GHz transmitters, received by two **RC832H** receivers into USB capture cards on the
ground station. A **433 MHz telemetry radio** pair, an **M9N GPS**, two **FlySky FS-iA6B** receivers (pilot and
co-pilot), a **servo** for the payload jaw, and our **sensor PCB** on TELEM3 for the atmospheric readings.

---

## Install

### Ubuntu (24.04, x86_64): one command

```bash
curl -fsSL https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install_apps.sh -o ~/install_apps.sh
bash ~/install_apps.sh ~/ISDC-27
```

[`install_apps.sh`](install_apps.sh) is **safe to run again** (that is also how you update) and keeps your settings
(camera URLs, map markers, flight data, 3D flights):

1. clones this repo to `~/ISDC-27` (or pulls `main`), then carries on with the copy of itself that came with the code;
2. **Telemetry**: downloads the v3.0 AppImage, checks its SHA-256, unpacks it and works around a packaging bug in
   that release (see [Known issues](#known-issues));
3. **Vision**: its Python environment (CPU PyTorch, Ultralytics, OpenCV, pymavlink, ~1.6 GB) and the YOLO model,
   so it works offline; Vision runs straight from the repo, so `git pull` updates it;
4. **Ground Station**: packages for every role (PyTorch with CUDA if it finds an NVIDIA GPU), AI models and offline
   map tiles; no start-at-login, you choose the role from the menu;
5. the three dock icons; opens port 8090 if the Ubuntu firewall is on, so other laptops can watch Vision.

To update later: `git -C ~/ISDC-27 pull`, then run the installer again if packages changed.

### Windows 11 and macOS

The same apps run natively through the platform layer, so a crew can mix Ubuntu, Windows and Mac laptops on one
wired LAN. Online, once:

**Windows 11** (PowerShell, not as admin; it asks once for the firewall):

```powershell
irm https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install.ps1 | iex
```

**macOS** (Terminal):

```bash
curl -fsSL https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install.sh | bash
```

Both install git and [uv](https://docs.astral.sh/uv/) if missing, clone to `~/ISDC-27`, set up Vision and the
Ground Station, install the Telemetry build for that OS from the newest `telemetry-v*` release (if one exists), and
add a **TeamMARS** icon that opens the launcher at http://localhost:8000 (pick this laptop's role, start and stop
apps, read their logs, see the laptop check). On an NVIDIA Windows laptop, set `$env:TEAMMARS_ROLE="front"` (or
`down`) first so the CUDA build of PyTorch is used.

The same commands work everywhere (`teammars.cmd` on Windows, `./teammars` on macOS/Linux):

| Command | What it does |
|---|---|
| `teammars check` | OS, cameras, radio, IP addresses, ports, installed apps |
| `teammars launcher` | the web menu at http://localhost:8000 |
| `teammars run pilot` / `stop pilot` / `status` | start, stop and watch any app in `teammars.toml` |
| `teammars install all [--role front]` | (re)install the Python environments |
| `teammars firewall` | let the other laptops reach this one (admin) |

The radio is a COM port on Windows and `/dev/cu.usbserial-*` on macOS, found automatically (CH340 radios need the
WCH driver on Windows). Capture cards are standard UVC devices everywhere; macOS asks once for Camera access.
Full guide: [docs/MULTIPLATFORM.md](docs/MULTIPLATFORM.md). Adding an app or role: [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Telemetry

![Telemetry live: satellite map, attitude and compass, both camera panels with YOLO boxes on camera 2](docs/images/telemetry_live.jpg)

A pilot-first ground control station: our modified **QGroundControl 5.1.5**. We changed only the interface;
MAVLink, flight modes, parameters and safety checks are QGroundControl's own. Above: the live app in the lab,
camera 2 running Vision (YOLO).

| | Stock QGroundControl 5.1.5 | **Telemetry v3.0** |
|---|---|---|
| **Where your eyes go** | Instruments bottom-right, actions top-left, status top: your gaze zig-zags | **Symmetric cockpit**: attitude + compass on the left at eye level, numbers centred on top, controls centred at the bottom |
| **Takeoff / Land / RTL / Pause** | Vertical strip in the top-left corner | **Centred row right above the status bar**: one short reach, same spot every flight |
| **Status bar** | Top | **Bottom**, like a car dashboard; menus open **upward** from where you clicked |
| **Live video** | One picture-in-picture | **Two camera panels**: RTSP / UDP / HTTP or **USB capture** (FPV receivers, HDMI grabbers), fill/fit, flip, mirror, swap, 3 widths, all remembered |
| **Two USB grabbers at once** | Not supported | Both at **1280×720 @ 60 fps** next to the drone link |
| **AI on the camera** | None | Panel 2 shows **Vision (YOLO)** by default (`http://127.0.0.1:8090/stream.mjpg`) |
| **Look** | Flat grey | **Black, purple and snow white**, no blur, so **no FPS cost**; safety colours untouched |

**With the Ground Station on the same laptop:** the Pilot role owns the radio and passes everything on over UDP
14550. In Telemetry turn **off** serial auto-connect (**Application Settings → Comm Links**: "SiK Radio",
"Pixhawk", "USB" off, "UDP" on). Two programs reading one radio each get half the data.

---

## Vision (YOLO)

![Vision viewer on the real down FPV camera: YOLO boxes, 18 fps, side panel with AI, colour, orientation and size](docs/images/vision_fpv_yolo.jpg)
<p align="center"><i>The real down camera (Caddx Ratel over 5.8 GHz into a USB capture card), YOLO on, side panel open.</i></p>

Click the **Vision (YOLO)** icon: no terminal, the browser opens the **camera list**.

1. **Pick a camera.** Every camera on this laptop is listed with a live thumbnail (webcam, capture card of an FPV
   receiver, HDMI grabber), plus a box for a network stream. Start it **with YOLO** or **camera only**; run several.
2. **Connect the drone's telemetry** (optional): pick the radio's port, press Connect, choose which values stay on
   every feed (height, battery, current, speed, climb, heading, GPS, mode).
3. **Watch it full screen**, here or on any laptop on the network (`http://<laptop-IP>:8090/cam/video2`). The side
   panel **shrinks the picture instead of covering it**:

| Control | Key | What it does | Applies to |
|---|---|---|---|
| Screenshot | `S` | full-resolution frame, with your colour and flips, downloaded instantly; the video keeps running | you |
| ↻ Reconnect camera | `R` | reopens the camera and the stream (also automatic after 3 s without a picture) | everyone |
| AI: YOLO / Motion / Edges / Off | `A` | objects (80 classes), moving things or edges (OpenCV), or camera only | everyone on this camera |
| Colour (LUT) + strength | | Natural, Punchy, Lift shadows, Cut haze, Mars dust, Warm, Cool, Night green, Mono; GPU, per viewer | you |
| Mirror / Upside down | `H` / `V` | flips the picture | you |
| Size: Full / 1080 / 720 / 480 / 360 | | less to send and decode for slow Wi-Fi | everyone on this camera |
| Full screen / Info | `F` / `I` | | you |

**30 fps with AI on.** The stream follows the camera (up to 30 fps) and draws the newest boxes the detector has
finished, so a slow detector makes boxes trail by a frame; it never slows the picture (measured: 30 fps out with a
detector taking 60 ms per frame).

Starting, stopping and quitting cameras, and starting a 3D flight, only work on the laptop running Vision. Viewers
can change AI, size, reconnect a camera and mark points. There is no password: anyone on the same network can
watch. Details: [`vision/README.md`](vision/README.md).

---

## 3D flight view: flying home blind

<p align="center"><a href="docs/media/flight_view_gps_test.mp4">▶ First real-GPS test of the flight view</a> (walking the drone
around with live telemetry; this recording is from before the satellite-map update, with the grid ground).</p>

**The problem:** the FPV video drops mid-flight and the pilot is blind. The telemetry radio usually still works,
but numbers alone don't tell you where the drone is or how to get it back.

**The answer:** **✈ 3D flight view** (button on the camera list, link in every viewer). It runs **separately from
the cameras**: it needs only the telemetry link and GPS.

- **On the real map.** The ground is **satellite imagery** (Esri World Imagery, the same offline tiles as the
  ground station's maps; missing tiles are fetched and kept whenever the laptop is online, like Mission Planner's
  cache). The drone is a **blue dot with a white outline** locked to its GPS position; the white tick on it shows
  where the nose points.
- **Three views:** **2D** = straight down, north up, locked on the drone, like Mission Planner. **3D** = tilted and
  following the drone: the dot floats at its **real height** with a line down to its spot on the map, so you see
  where it is with respect to the ground. **Free view** = drag to rotate, Shift/right-drag to move, wheel to zoom,
  like a 3D model (touching the view switches to it; 2D or 3D locks back on the drone).
- **▶ Start flight** records the path: metres east, north and up from **home** (the autopilot's home, where RTL
  goes), with its shadow on the ground and height poles in 3D.
- **Way home**, top left, big: **distance to home**, **which way to turn from the current heading** ("turn LEFT
  40°"), height, heading and speed. The arrow points where to go relative to the nose.
- **📍 Mark a point with a note** (`M`): the drone's position now, or **click anywhere on the path** to mark that
  spot ("red box under the tree"). Marks get their GPS coordinates, are listed in the panel (click one to fly the
  view there, edit or delete it), and are shared with every laptop at once.
- **Telemetry lost?** The path and the **last known position** stay on screen under a red banner while the link
  reconnects every 3 s; the gap is drawn dashed, because it is not flown path.
- **Saved after every change** to `vision/flights/flight_<date>.json` (path, marks, notes, GPS), so a crash or a
  closed lid loses nothing; the last flight comes back when Vision starts. Useful for the post-flight report too.

It needs a **GPS position** (outdoors, 3D fix); indoors it says so and waits. Download the map for the field
once while online: `ground_station/.venv/bin/python ground_station/tools/prefetch_tiles.py --preset thapar` (or
`--preset dsu`); without tiles the view falls back to a grid.

---

## Ground Station

The crew setup for competition day: four laptops on a wired switch, one job each, fully offline.

| Role | Runs | Plugged in |
|---|---|---|
| **Pilot** | telemetry hub + pilot screen (height in ft/cm with the 25 ft limit, warnings with their cause, prearm messages, yaw from takeoff, distance home, battery, mode, GPS, map) | 433 MHz radio |
| **Mission** | sensor readings log, map with takeoff + markers, down camera in a corner, object names for the presentation | nothing |
| **Front camera** | denoise, red boxes, obstacle warning, recording | front receiver's capture card |
| **Down camera** | denoise, red boxes, height in cm, object names (YOLO-World), recording | down receiver's capture card |


Click the **Ground Station** icon and pick what this laptop runs: **Pilot**, **Mission**, **Front camera** or
**Down camera** (on Windows/macOS: the TeamMARS launcher). Click it again, or right-click → **Stop ground
station**, to stop it. **Closing a camera window stops that camera.** A crash or hang restarts the role within ~2 s.
One role per laptop at a time (Pilot and Mission share port 8080; the camera roles share 8090 with Vision).

Settings: [`ground_station/config.json`](ground_station/config.json), one file for all four laptops (IPs, camera
device numbers, radio port, `battery_cells`, `map.start`). Everything else (network, each screen, cameras,
post-flight video with flight data, competition-day checklist, ESP32 sensor sketch):
[`ground_station/README.md`](ground_station/README.md).

---

## When a link drops: reconnecting by design

Mid-flight, a dead screen is a risk, never a help. So every link retries on its own, forever, until you stop it:

| Link | Lost when | What happens | What you see |
|---|---|---|---|
| **Telemetry in Vision** | 3 s without a heartbeat | the port is reopened every 3 s; a drone powered on *after* Connect is picked up too | last values, dimmed, "TELEMETRY LOST · reconnecting (n) · last values" |
| **Telemetry in the Pilot hub** | 3 s without a heartbeat | the radio port is reopened every 3 s; an unplugged USB radio is reopened when it is back | "TELEMETRY LOST: no heartbeat for n s: reconnecting every 3 s" |
| **A camera in Vision** | 3 s without a new frame (frozen capture card, unplugged, receiver reset) | the camera is reopened on a fresh reader; the viewers reload the stream by themselves | "Camera lost: reconnecting, attempt n… (R = try now)" |
| **The stream to a viewer** | Vision restarted, Wi-Fi blip | the page reconnects every second | the picture comes back |
| **Ground station camera roles** | frozen feed | the capture card is closed and reopened (~0.5-1 s), the role restarts if it hangs | status on the screens |

---

## Troubleshooting

The red warning on the pilot screen says **why**:

| Message | Fix |
|---|---|
| no radio found | Plug in the 433 MHz USB radio; without it the Pixhawk's own USB cable is used |
| *program* also has *port* open | Close it, or turn off its serial auto-connect (Telemetry gets the data over UDP 14550) |
| garbled data | `telemetry.baud` must match ArduPilot `SERIAL1_BAUD` (57 = 57600) |
| heartbeat from system N | Set `telemetry.autopilot_sysid` to the drone's `SYSID_THISMAV` |
| no data | Drone powered? Both radios paired (LEDs solid green)? |

**Test the link on its own** (stop the Pilot role and close Telemetry first):

```bash
cd ~/ISDC-27/ground_station && .venv/bin/python tools/link_test.py
```

**Normal indoors, not bugs:** `NO GPS FIX` / `0 sat`, `EKF NOT OK`, a negative height after hours powered
(barometer drift; it zeroes at arming), the other laptops shown `DOWN` when only one runs, and the 3D view waiting
for GPS.

**Battery % reads 0 % but the pack feels fine?** It is the lower of the flight controller's estimate and the
voltage curve. If the current shows `0.0 A` in flight, check the power module (`BATT_MONITOR`, `BATT_CURR_PIN`,
`BATT_AMP_PERVLT`): until then, mAh-based failsafes cannot be trusted.

### Known issues

- **Telemetry v3.0 AppImage** starts the first executable inside it, which can be a settings file or a leftover
  v2.2 program packed in by mistake. `install_apps.sh` unpacks it and removes both, so the dock icon starts the
  real v3.0; running the downloaded AppImage directly is affected until a clean v3.1 is built.
- On a 57600-baud radio Garud's streams use most of the link (~7 % garbled packets measured on the bench). If
  heartbeats keep dropping for a few seconds, lower the stream rates (`SR1_*`) on the drone.

---

## Measured, not guessed

| What | Result | On |
|---|---|---|
| YOLO11n object detection | **27-29 ms per frame, ~18.6-20 fps** | laptop CPU (i7-10750H), no GPU |
| Vision video with AI on | **30 fps out** with a 60 ms detector (video and AI decoupled) | test pattern, measured at the stream |
| Telemetry app with both camera feeds live | **~30 % of one CPU core** | i7-10750H |
| Two USB capture adapters at once | **1280×720 @ 60 fps each**, alongside the drone link | Telemetry |
| Telemetry link test on Garud | **~107 messages/s**, battery, attitude, sensors all arriving | 433 MHz radio, bench |
| Recovery after a 10 s telemetry outage | reconnected **within 3 s** of the drone being heard again (the port is retried every 3 s) | self-test with a fake autopilot |
| Recovery after a frozen camera | reopened **3 s** after the last frame | self-test |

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
backs up every parameter first, writes only the names you list, and reads each one back. Calibration values are
never touched.

---

## What is in this repo

| Path | Contents |
|---|---|
| [`install_apps.sh`](install_apps.sh) · [`install.sh`](install.sh) · [`install.ps1`](install.ps1) | Install / update on Ubuntu · macOS · Windows |
| [`teammars.py`](teammars.py) · [`teammars.toml`](teammars.toml) · [`teammars_platform/`](teammars_platform/) | The cross-platform command, the app manifest, the OS layer |
| [`telemetry/qgc/`](telemetry/qgc/) | Only the QGroundControl files we changed or added |
| [`vision/`](vision/) | Vision: `teammars_vision.py` (camera server, telemetry, flight recorder), `web/` (camera list, viewer, 3D flight), self-tests |
| [`ground_station/`](ground_station/) | The four-laptop ground station: role menu, hub, screens, cameras, docs, tools |
| [`params/`](params/) | Garud's parameter lists and the safe sync tool |
| [`tests/`](tests/) · [`.github/workflows/`](.github/workflows/) | Tests and CI on Ubuntu, Windows and macOS |
| [`brand/`](brand/) | TeamMARS logo and app icons |
| [`SETUP_LOG.md`](SETUP_LOG.md) | Every step of the Telemetry build, in order |

**Branches:** `main` is this version; [`old-version`](https://github.com/prashaantsharma07/ISDC-27/tree/old-version)
keeps the apps as they were before the Vision camera server and the ground-station role menu.

## Rebuild from source

```bash
APPIMAGE=1 telemetry/build.sh   # Telemetry (+ AppImage); needs the Qt toolchain in SETUP_LOG.md
vision/setup.sh                 # Vision packages + model
ground_station/setup.sh all     # Ground Station packages for every role
python -m unittest discover -s tests && (cd vision && python -I test_telemetry.py && python -I test_camera.py)
```

## The team

![TeamMARS](docs/images/team.jpg)
<p align="center"><b>TeamMARS</b> · Mechatronics and Robotics Society, Thapar Institute of Engineering and Technology</p>

## Credits and licence

- [QGroundControl](https://github.com/mavlink/qgroundcontrol): Dronecode / QGroundControl developers (GPL-3.0 option of its dual licence)
- [Ultralytics YOLO](https://github.com/ultralytics/ultralytics) (AGPL-3.0) and [OpenCV](https://opencv.org) (Apache-2.0)
- [pymavlink](https://github.com/ArduPilot/pymavlink) (LGPL-3.0) and [Leaflet](https://leafletjs.com) (BSD-2-Clause)

Our changes are released under GPL-3.0; see [`LICENSE`](LICENSE).
