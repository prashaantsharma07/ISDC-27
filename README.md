<p align="center"><img src="brand/MARS_logo_256.png" width="140" alt="TeamMARS logo"></p>

<h1 align="center">TeamMARS Ground Station Suite</h1>
<p align="center"><b>Mechatronics and Robotics Society · Thapar Institute of Engineering and Technology, Patiala</b><br>
The software our crew flies <b>Garud 2.0</b> with at the <b>International Space Drone Challenge (ISDC)</b>.</p>

<p align="center"><img src="docs/images/garud.jpg" width="340" alt="Garud 2.0, our quadcopter, in the lab"><br><b>Garud 2.0</b></p>

<table align="center"><tr>
<td align="center" width="240"><a href="#telemetry"><img src="brand/telemetry_icon.png" width="96" alt="Telemetry icon"></a><br><b>Telemetry</b><br>fly the drone</td>
<td align="center" width="240"><a href="#ground-station"><img src="brand/MARS_logo_256.png" width="96" alt="Ground Station icon"></a><br><b>Ground Station</b><br>map the flight</td>
<td align="center" width="240"><a href="#vision-yolo"><img src="brand/vision_icon.png" width="96" alt="Vision (YOLO) icon"></a><br><b>Vision (YOLO)</b><br>see and detect</td>
</tr></table>

![The whole of TeamMARS](docs/images/team.jpg)
<p align="center"><b>TeamMARS</b> · the people behind it</p>

**Contents:** [Why we built it](#why-we-built-it) · [The apps](#the-apps) · [Garud 2.0](#garud-20-the-drone) ·
[How it fits together](#how-it-fits-together) · [Install](#install) · [First start](#first-start) ·
[Four laptops](#four-laptops-on-one-switch) · [When a link drops](#when-a-link-drops) ·
[Troubleshooting](#troubleshooting) · [Safer parameters](#safer-parameters) · [Repo map](#what-is-in-this-repo)

---

## Why we built it

<table><tr>
<td width="46%"><img src="docs/images/field_night_flight.jpg" alt="Garud flying at night over the crew"></td>
<td>
<p><i>Fifteen minutes. One manually flown drone. Two FPV cameras, a 433 MHz radio, no internet, and no second chances.</i></p>
<p>In that one window the crew delivers a payload, blows dust off a rover's solar panels, logs atmospheric data, and finds and identifies items.</p>
<p>Our software answers what went wrong, or could have: a camera that froze, a radio that never came back, a battery that said 100 % on an empty pack.</p>
<p><b>Field test at night:</b> both FPV feeds live on the laptop, then Garud overhead.</p>
<p><img src="docs/media/field_test_night.gif" width="100%" alt="Night field test: both FPV feeds, then the drone flying"><br>
<a href="docs/media/field_test_night.mp4">▶ Watch the full clip</a></p>
</td>
</tr></table>

| The problem | Our answer |
|---|---|
| Two FPV feeds meant two extra monitors | Both feeds inside Telemetry, and any camera full screen on any laptop |
| The radio drops out and the software gives up | The Ground Station reopens the link every 3 s until the drone answers |
| USB capture cards freeze without an error | A watchdog reopens the camera 3 s after the last frame |
| Two programs fought over one radio | One owner, Telemetry, which passes the data on |
| "Where was that reading taken?" | Mark and name any point on the path; height and sensor values are saved with it |
| AI slowed the video down | Video and AI run separately, so the picture stays smooth |
| No internet at the venue | Maps, AI model and every page work offline |
| Low battery did nothing, and the fence was below the RTL height | [Safer parameters](#safer-parameters), written only to a disarmed drone |

**Measured, not guessed**

| What | Result | On |
|---|---|---|
| YOLO11n object detection | 27 to 29 ms per frame, about 18.6 to 20 fps | laptop CPU (i7-10750H), no GPU |
| Vision video with AI on | 30 fps, even with a 60 ms detector | test pattern |
| Two USB capture cards at once | 1280×720 at 60 fps each | Telemetry, with the drone link running |
| Telemetry with both cameras live | about 30 % of one CPU core | i7-10750H |
| Garud's telemetry link | about 107 messages/s | 433 MHz radio, on the bench |

---

## The apps

| App | What it is for | Who looks at it | Opens at |
|---|---|---|---|
| **Telemetry** | Fly: attitude, battery, modes, takeoff / land / RTL, both FPV pictures. **Owns the 433 MHz radio** | Pilot | dock icon |
| **Ground Station** | Log the mission: live 2D satellite map, flight path from the start point, points you mark and name, each with height and sensor readings | Mission crew | `http://localhost:8080` |
| **Vision** | See: every camera full screen, YOLO object detection | Camera crew | `http://localhost:8090` |

### Telemetry

![Telemetry live: satellite map, attitude and compass, both camera panels](docs/images/telemetry_live.jpg)

Our modified **QGroundControl 5.1.5**: attitude and compass at eye level on the left, actions centred at the bottom, two
camera panels (USB capture or network; panel 2 shows Vision by default). We changed only the interface; MAVLink, modes,
parameters and safety checks are QGroundControl's own.

### Ground Station

![The Ground Station: flight path on the satellite map, start point, named marks with height and sensor readings](docs/images/ground_station_map.jpg)
<p align="center"><i>This flight is <b>simulated</b> (no drone was in the air for the Ground Station screenshots).</i></p>

- **The path draws itself** from GPS on the real satellite map. The **start point** is marked. Recording starts when you
  press *Start flight*, or **by itself when the drone arms**, so a forgotten button cannot lose a flight.
- **Mark a point during the flight:** press **Mark point** (or `M`). The position and the data are saved at that instant;
  type the name afterwards.
- **Mark a point on the path, during or after the flight:** click the path. The mark gets the height and the
  readings **of the moment the drone was there**, because the whole path is stored with them.
- **Old flights:** pick one from the list, then mark, rename or delete points as usual.
- **Any laptop** may mark and name points. Starting and stopping a flight and the connection settings belong to the host.

![A mark's details: height, time and every sensor reading](docs/images/ground_station_mark.jpg)

Every mark saves:

| | |
|---|---|
| **Place and time** | latitude, longitude, time |
| **Height** | with its source: down rangefinder below 7 m, otherwise height above home |
| **Sensor PCB** | CO, NH₃, NO₂ (raw counts and mV), pressure, temperature, humidity |
| **Battery** | voltage |

- The gas channels are **raw values, not calibrated ppm**: use them to compare places.
- A reading older than 5 s is left out, never saved as if it were current.
- Files: `ground_station/flights/flight_<date>.json`, saved every 5 s and after every mark. If the app or laptop
  dies mid-flight, starting it again within 10 minutes carries on with the same flight.
- **Maps work offline.** The installer downloads the practice field (Thapar) and the venue (DSU). For another place, online:
  `cd ground_station && .venv/bin/python tools/prefetch_tiles.py --place "place name"`

### Vision (YOLO)

![Vision: the camera list](docs/images/vision_cameras.jpg)
![Vision on the real down FPV camera: YOLO boxes and the side panel](docs/images/vision_fpv_yolo.jpg)
<p align="center"><i>Top: the camera list playing our night-flight clip and the test pattern. Bottom: the real down camera (Caddx Ratel over 5.8 GHz into a USB capture card), YOLO on.</i></p>

Cameras only. Pick a camera, start it **with YOLO** or **camera only**, and watch it full screen on any laptop.

| Control | Key | What it does | Applies to |
|---|---|---|---|
| Screenshot | `S` | full-resolution frame, saved at once; the video keeps running | you |
| Reconnect camera | `R` | reopens the camera (also automatic after 3 s without a picture) | everyone |
| AI: YOLO / Motion / Edges / Off | `A` | objects (80 classes), moving things, outlines, or camera only | everyone |
| Colour + strength | | nine looks, such as *Cut haze* and *Mars dust* | you |
| Mirror / Upside down | `H` / `V` | flips the picture | you |
| Size: Full to 360 | | smaller = less network traffic | everyone |
| Options / Full screen | `Tab` / `F` | two large buttons on the picture, also in full screen | you |
| Info | `I` | frame rate, size and what the AI sees | you |
| Screen colours | | *Dark*, *Sunlight* or *Yellow on black* | you, in both apps |

![The Ground Station in the Sunlight colours](docs/images/ground_station_sunlight.jpg)

**In bright sun:** choose *Sunlight* (black on white) or *Yellow on black* at the top of the Ground Station or Vision. Each
laptop keeps its own choice, for both apps. Turn the screen brightness up too: that helps more than any colour.

![Opening screens of the Ground Station and Vision](docs/images/intro.jpg)

**Opening screen:** press the MARS logo or any key. It shows once per browser tab, and the Ground Station skips it when the
drone is armed or a flight is being recorded.

**In progress: Clear view (beta).** We are testing a local filter that straightens the fisheye of our analog FPV cameras
and calms the noise in the picture. It is not in this repo yet.

Video and AI run separately, so a slow detector makes boxes trail; it does not slow the picture.
Details: [`vision/README.md`](vision/README.md).

---

## Garud 2.0, the drone

ZD550 quad, ~2 kg, Pixhawk 6C Pro with ArduCopter, 4S LiPo. Two FPV cameras (B19 front, Caddx Ratel down) on
Zeus HGLRC 5.8 GHz transmitters, received by two RC832H receivers into USB capture cards. A 433 MHz telemetry radio, M9N GPS,
two FlySky FS-iA6B receivers, a servo jaw, and our own sensor PCB on TELEM3.

<p align="center"><img src="docs/images/garud_wiring.jpg" width="620" alt="Garud 2.0 wiring: flight controller, GPS, radios, cameras, sensor PCB, servo, power"></p>

---

## How it fits together

```mermaid
flowchart LR
  subgraph Garud
    PCB[Sensor PCB<br>gas, pressure, temperature, humidity] -->|TELEM3| FC[Pixhawk 6C]
    CAM[Two FPV cameras]
  end
  subgraph Host[Host laptop]
    T[Telemetry<br>owns the radio] -->|MAVLink, UDP 14445| G[Ground Station :8080]
    V[Vision :8090] -->|YOLO picture| T
  end
  FC -->|433 MHz radio| T
  CAM -->|5.8 GHz, USB capture cards| V
  G --> S{{Gigabit switch / router}}
  V --> S
  S --> L[Three laptops, browser only]
```

**Why the split:** a serial radio can be read by one program only. When two apps opened it, each got half the bytes. So
Telemetry has the radio, the Ground Station gets a copy of the data, and Vision needs no drone data at all.
**Nothing here flies the drone by itself**; the Ground Station and Vision never send it a heartbeat or a flight command.

---

## Install

### Ubuntu (24.04, x86_64): one command

```bash
curl -fsSL https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install_apps.sh -o ~/install_apps.sh
bash ~/install_apps.sh ~/ISDC-27
```

[`install_apps.sh`](install_apps.sh) is **safe to run again** (that is also how you update) and keeps your settings
(camera URLs, recorded flights, maps):

1. clones this repo to `~/ISDC-27` (or pulls `main`), then carries on with the copy of itself that came with the code;
2. **Telemetry**: downloads the v3.0 AppImage, checks its SHA-256, unpacks it and works around a packaging bug in
   that release (see [Known issues](#known-issues));
3. **Vision**: its Python environment (CPU PyTorch, Ultralytics, OpenCV, ~1.6 GB) and the YOLO model;
   **Ground Station**: a small Python environment and the offline maps of our two fields. Both run straight from the
   repo, so `git pull` updates them;
4. the three dock icons; opens ports 8080 and 8090 if the Ubuntu firewall is on, so the other laptops can watch.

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

Both install git and [uv](https://docs.astral.sh/uv/) if missing, clone to `~/ISDC-27`, set up the Ground Station and Vision,
install the Telemetry build for that OS from the newest `telemetry-v*` release (if one exists), and
add a **TeamMARS** icon that opens the launcher at http://localhost:8000 (start and stop
the apps, read their logs, see the laptop check). To update, run the same command again.

The same commands work everywhere (`teammars.cmd` on Windows, `./teammars` on macOS/Linux):

| Command | What it does |
|---|---|
| `teammars check` | OS, cameras, radio, IP addresses, ports, installed apps |
| `teammars launcher` | the web menu at http://localhost:8000 |
| `teammars run ground_station` / `run vision` / `stop all` / `status` | start, stop and watch any app in `teammars.toml` |
| `teammars install all` | (re)install the Python environment |
| `teammars firewall` | let the other laptops reach this one (admin) |

The radio is a COM port on Windows and `/dev/cu.usbserial-*` on macOS, found automatically (CH340 radios need the
WCH driver on Windows). Capture cards are standard UVC devices everywhere; macOS asks once for Camera access.
Full guide: [docs/MULTIPLATFORM.md](docs/MULTIPLATFORM.md). Adding an app: [CONTRIBUTING.md](CONTRIBUTING.md).

## First start

1. [Install](#install) once, online. Three icons appear on the dock.
2. Open **Telemetry** with the radio plugged in and wait for the drone.
3. **Once per laptop:** in Telemetry open *Application Settings → MAVLink* and enable **forwarding** to `localhost:14445`.
   This is what feeds the Ground Station.
4. Open **Ground Station**. The pill at the top turns green: *Connected*.
5. Open **Vision** and start the cameras.

---

## Four laptops on one switch

**One host laptop** has the radio, the capture cards and all three apps. **The other three install nothing**: they open
two addresses in a browser. The host shows them under *Open on other laptops*:

```
http://<host IP>:8080    the map
http://<host IP>:8090    the cameras
```

**Do not use port forwarding.** It lets people in from *outside* a network. Laptops on the same D-Link reach each
other already, and these pages have no password.

1. **Use cables, and a gigabit switch or router** (D-Link or any other). No internet needed.
2. **Turn its Wi-Fi off at the field.** 2.4 GHz is also the FlySky control link's band, 5.8 GHz is also the FPV video's.
3. **Give the host a fixed address** so the links never change: reserve its IP in the D-Link's DHCP page, or with a plain
   switch set `192.168.50.1`, `.2`, `.3`, `.4` by hand (mask `255.255.255.0`).
4. Test it before the window: open both links on all three laptops.

**Why gigabit:** Vision sends each viewer its own copy. Measured on our own pictures at 30 fps, per camera and per viewer:

| Size | Network traffic | 2 cameras × 3 laptops |
|---|---|---|
| 720 | 17 to 33 Mbit/s | 100 to 200 Mbit/s: **too much for a 100 Mbit D-Link** |
| 480 | 10 to 18 Mbit/s | 60 to 107 Mbit/s: borderline on 100 Mbit |
| 360 | 7 to 11 Mbit/s | 40 to 65 Mbit/s: fits |

**The weak spot is the host.** If it dies, all screens go. Install the apps on a second laptop too, so the radio and capture
cards can move over.

## When a link drops

Every link retries by itself until you stop it.

| Link | Lost when | What happens | What you see |
|---|---|---|---|
| **Drone → Ground Station** | 3 s without a heartbeat | reopened every 3 s, forever; a replugged USB radio is found under its new name | last values dimmed, a red *Reconnecting* message, the drone grey at its last position |
| **Camera → Vision** | 3 s without a new frame | the camera is reopened | "Camera lost: reconnecting…" |
| **Host → another laptop** | cable out, app restarted | the page keeps retrying | the picture or the map comes back |

![Telemetry lost: last values stay, reconnecting](docs/images/ground_station_lost.jpg)

---

## Troubleshooting

| What you see | Fix |
|---|---|
| Ground Station: *No telemetry yet, still listening* | Is Telemetry open and connected? Is MAVLink forwarding to `localhost:14445` on? |
| Ground Station: *… is in use by …* | Another program has the radio. Close it, or choose *From the Telemetry app* in the connection settings |
| *No heartbeat … yet* on a direct radio | Drone powered? Radio 57600, Pixhawk USB 115200? Both radio LEDs solid green? |
| No path on the map | It needs a GPS fix, so be outdoors |
| Grid instead of the satellite map | Tiles are missing: run `prefetch_tiles.py` once, online |
| Sensors show *no data* | See [`esp32/README.md`](esp32/README.md): SERIAL5, baud, shared ground |
| Another laptop cannot open the page | Same switch? Host firewall: `teammars firewall` |
| Battery % looks wrong, or current shows 0.0 A | Trust the voltage. Check `BATT_MONITOR`, `BATT_CURR_PIN`, `BATT_AMP_PERVLT` |

### Known issues

- The Telemetry v3.0 AppImage can start the wrong file inside it. `install_apps.sh` works around this; starting the
  downloaded AppImage directly does not.
- On a 57600-baud radio Garud's streams use most of the link. If heartbeats keep dropping, lower `SR1_*` on the drone.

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
| [`ground_station/`](ground_station/) | The map app: `ground_station.py`, `web/`, its self-test, the map download |
| [`vision/`](vision/) | The camera app: `teammars_vision.py`, `web/`, its self-test |
| [`telemetry/qgc/`](telemetry/qgc/) | Only the QGroundControl files we changed or added |
| [`esp32/`](esp32/) | Firmware of the sensor PCB |
| [`params/`](params/) | Garud's parameter lists and the safe sync tool |
| [`install_apps.sh`](install_apps.sh) · [`install.sh`](install.sh) · [`install.ps1`](install.ps1) | Install / update on Ubuntu · macOS · Windows |
| [`teammars.py`](teammars.py) · [`teammars.toml`](teammars.toml) · [`teammars_platform/`](teammars_platform/) | The `teammars` command, the app list, the OS layer |
| [`tests/`](tests/) · [`.github/workflows/`](.github/workflows/) | Tests and CI on Ubuntu, Windows and macOS |
| [`SETUP_LOG.md`](SETUP_LOG.md) | Every step of the Telemetry build |

The earlier four-laptop Ground Station is in commit `0d89caf`; Vision with its own telemetry and 3D view is in `a701a88`.

```bash
python -m unittest discover -s tests                         # platform layer and launcher
ground_station/.venv/bin/python -I ground_station/test_ground_station.py   # link, recorder, marks
vision/.venv/bin/python -I vision/test_camera.py             # camera watchdog
```

## Credits and licence

- [QGroundControl](https://github.com/mavlink/qgroundcontrol): Dronecode / QGroundControl developers (GPL-3.0 option of its dual licence)
- [Ultralytics YOLO](https://github.com/ultralytics/ultralytics) (AGPL-3.0) and [OpenCV](https://opencv.org) (Apache-2.0)
- [pymavlink](https://github.com/ArduPilot/pymavlink) (LGPL-3.0) and [Leaflet](https://leafletjs.com) (BSD-2-Clause)

Our changes are released under GPL-3.0; see [`LICENSE`](LICENSE).
