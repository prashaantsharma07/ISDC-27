# Vision (YOLO) — AI on the drone camera

Optional helper for **Telemetry**. It reads the drone camera, runs **YOLO object detection**
(or a light **OpenCV** filter) and streams the annotated picture to **camera panel 2**.

| Mode | What it shows | Cost |
|---|---|---|
| `yolo` (default) | boxes + labels for 80 object classes (people, cars, trucks, boats, animals…) | YOLO11n: **27 ms/frame, ~18.6 fps on an i7-10750H CPU** (measured) |
| `motion` | boxes around anything moving (OpenCV background subtraction) | very light |
| `edges` | edge outline view (OpenCV Canny) — helps in haze / low contrast | very light |
| `none` | pass-through | — |

**Why a separate process?** AI is heavy. Running it outside Telemetry means it can never freeze
telemetry, the map or the controls. If it stops, panel 2 just shows "Connecting…" and keeps retrying.

## Use

```bash
./setup.sh            # once, online (~1.6 GB: CPU PyTorch + Ultralytics + OpenCV + the YOLO model + pymavlink + field maps)
./run_vision.sh       # or click "Vision (YOLO)" on the dock
```

1. The browser opens the **camera picker**: every camera on this laptop with a live thumbnail, plus a box
   for a network stream (RTSP / UDP / HTTP). Start one **with YOLO** or **camera only**. You can run several.
2. Each camera gets its own full-screen page, e.g. `http://<laptop-IP>:8090/cam/video2`. Any laptop on the
   same network can open it (the picker shows the address). Many viewers per camera are fine.
3. The control panel slides in from the right and **shrinks the picture instead of covering it**
   (`Tab` hides it):

| Control | What it does | Who it affects |
|---|---|---|
| Screenshot (`S`) | full-resolution frame from the camera, with your colour + flips, downloaded at once; the video keeps running | you |
| ↻ Reconnect camera (`R`) | reopens the camera and the stream; happens by itself after 3 s without a new frame (frozen capture card, unplugged, receiver reset) | everyone on this camera |
| AI: YOLO / Motion / Edges / Off (`A`) | objects (YOLO), moving things or edge view (OpenCV), or camera only | everyone on this camera |
| Colour (LUT) + strength | Natural, Punchy, Lift shadows, Cut haze, Mars dust, Warm, Cool, Night green, Mono, done by the browser's GPU | you |
| Mirror (`H`) / Upside down (`V`) | flips the picture | you |
| Size: Full / 1080 / 720 / 480 / 360 | smaller = less to send and decode, for slow Wi-Fi or a weak laptop | everyone on this camera |
| Full screen (`F`, or double-click) | | you |

**Drone telemetry on the feed (MAVLink).** At the top of the camera picker:
1. Plug in the telemetry radio (or the Pixhawk USB cable), pick its port and baud (radio 57600, Pixhawk USB 115200),
   press **Connect**. Vision waits up to 5 s for the autopilot's heartbeat and shows *✓ Connected · Quadrotor, system 1*
   if one arrives; otherwise it says why (no heartbeat, wrong baud, port held by another program) **and keeps
   trying**, so a drone powered on after Connect is picked up without pressing anything.
2. Tick what to keep on screen: **height above ground** (down rangefinder below 7 m, else height above home),
   **battery voltage**, current, ground speed, climb rate, heading, GPS, flight mode.

The values sit along the bottom of every camera page, update 5× a second and stay on for the whole flight
(`Tab` / Info don't hide them). If heartbeats stop for 3 s, a red **TELEMETRY LOST · reconnecting** shows, the last values stay (dimmed) and the
port is reopened every 3 s until the drone answers again, for the whole flight; Disconnect is the only way to stop it. Vision only listens (it sends no heartbeats), so it never masks
a lost ground station from the autopilot's failsafe. A serial port can only be opened by one program: if Telemetry
or QGC has the radio, forward MAVLink to Vision over UDP and type that as the port (e.g. `udpin:0.0.0.0:14551`).

**3D flight view (`/flight`).** For when the FPV video drops and the pilot is blind: the drone as a blue dot on the
satellite map (offline tiles in `tiles/`, downloaded by `tools/prefetch_tiles.py`, missing ones fetched and kept when online), in **2D**
(straight down, north up), **3D** (tilted, the dot at its real height with a line to the ground) or **Free view**
(rotate / move / zoom), with its path, the way home ("turn LEFT 40°, 32 m"), height, heading and speed. **Start flight** records; **Mark** (`M`) or a click on the path adds a point with
a note, shared with every laptop. It needs no camera, keeps the last known position while telemetry reconnects, and
saves everything to `flights/flight_<date>.json` after each change. Start/stop on the host laptop; anyone can mark.

**Self-tests:** `.venv/bin/python -I test_telemetry.py` (link, reconnect, flight recorder) and
`.venv/bin/python -I test_camera.py` (frozen camera watchdog, Reconnect).

**Frame rate.** Video and AI run separately: the stream follows the camera (up to 30 fps) and draws the newest
boxes the detector has finished. A slow detector makes the boxes trail by a frame or two, but it never slows
the picture (measured: 30 fps out with a 60 ms detector). A camera that gives only 15 fps (dim light)
still gives 15.

Telemetry's camera panel 2 default (`http://127.0.0.1:8090/stream.mjpg`) shows the first running camera.
Starting, stopping and quitting cameras only works on the laptop running Vision; viewers on other laptops can
change AI and size. Log when started from the dock: `~/.cache/teammars-vision.log`.

Notes
- **USB capture adapters** (FPV receiver / HDMI grabber): pick it in the camera picker (or `./run_vision.sh --source 2` for
  `/dev/video2`). A USB device can only be opened by one program — let the helper have it and watch panel 2.
- Best with **RTSP** cameras (several viewers can share one stream). A UDP stream can only be received by one
  program: give the helper the camera and use panel 2 for the picture.
- The YOLO model `yolo11n.pt` (~5 MB) is downloaded by `setup.sh`, so Vision works offline.
- No picture on other laptops? The Ubuntu firewall may be on: `sudo ufw allow 8090/tcp`.
