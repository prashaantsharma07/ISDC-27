# Vision (YOLO) — AI on the drone camera

Optional helper for **Telemetry** (cameras only: no drone data or maps). It reads the drone camera, runs **YOLO object detection**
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
./setup.sh            # once, online (~1.6 GB: CPU PyTorch + Ultralytics + OpenCV + the YOLO model)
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

**Map.** Vision is cameras only. The live map, the flight path and marked points are the separate **Ground Station**
app (port 8080): the **Map** tab at the top of the camera picker (and the Map link in the control panel) opens it.

**Self-test:** `.venv/bin/python -I test_camera.py` (frozen camera watchdog, Reconnect).

**Frame rate.** Video and AI run separately: the stream follows the camera (up to 30 fps) and draws the newest
boxes the detector has finished. A slow detector makes the boxes trail by a frame or two, but it never slows
the picture (measured: 30 fps out with a 60 ms detector). A camera that gives only 15 fps (dim light)
still gives 15.

**Detection log.** In YOLO mode, a `car` or `backpack` seen 3 results in a row is saved to `detections/`
(at most every 15 s per object and camera). Map pins are **off** by default: switch **Map pins** on in the viewer
of the down camera. If Ground Station is recording with a fresh GPS fix, it gets a pin at the drone's position,
shown in lilac. Change the list in `detlog.py`; for a Ground Station on another laptop set
`TEAMMARS_GS_URL=http://<its IP>:8080`. Self-test: `.venv/bin/python -I test_detlog.py`.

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
