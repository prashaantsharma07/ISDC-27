# 5. Camera laptops (FRONT and DOWN)

`python gs.py front` / `python gs.py down`. The video opens full screen.

Keys: **F** full screen on/off, **B** red boxes on/off, **S** save a still (with GPS/height),
**R** start/stop recording by hand. Closing the window stops this camera role (start it again from the Ground Station menu).

## Latency

What the software adds, per frame (one PAL frame = 40 ms):

| Step | Cost | Notes |
|---|---|---|
| capture buffer | 0-80 ms | the capture thread keeps only the newest frame, but some drivers queue frames anyway. `python gs.py check` measures it ("queued frames after a pause"). On Windows try `"backend": "msmf"` vs `"dshow"`. |
| MJPG decode | ~3-5 ms | if your card offers it, `"capture_size": [720, 576], "fourcc": "YUYV"` skips the JPEG decode and the resize |
| cleanup (crop, blend, median, temporal) | ~5-10 ms | `denoise.low_latency: true` skips the blend and temporal filter (no frame averaging at all), or set `denoise.temporal` to 0.2 |
| dropout HOLD | up to 150 ms | only on frames wrecked by RF; shows `HOLD` |
| overlays + window | ~2-5 ms + one screen refresh | |
| stream to mission | encoded on its own thread, only while watched, sent immediately (TCP_NODELAY) | the mission corner adds ~30-60 ms in the browser; fly from the camera laptops |
| detectors | never delay the picture | boxes are hidden if older than 0.3 s (object names 0.5 s); OpenCV/PyTorch limited to 2 threads so they don't starve the video |
| stills, CSV, recording | background threads | |

Telemetry: ArduPilot is asked for attitude, position, speed and rangefinder at 10 Hz. The pilot
laptop sends them to the others at 20 Hz, and the pilot/mission screens refresh at 15 Hz.

Most of the remaining ground-side delay is hardware: the AV-to-HDMI converter plus the USB capture
card (typically 50-100 ms). A capture card that takes composite (AV) directly removes the converter.

## GPU use (automatic)

At start-up each camera program checks the laptop and picks the device by itself (no setting
needed): NVIDIA GPU (CUDA), else Intel GPU through PyTorch `xpu` if that build is installed,
else the CPU. It prints the choice in its log, shows `GPU` or `CPU` in the video's status line
and on every screen's top bar (hover over the pill to see the model), and `python gs.py check` lists
where each stage runs.

| Stage | With a GPU | Without |
|---|---|---|
| live cleanup (blend, median, temporal) | GPU, ~1-2 ms | OpenCV on the CPU, ~5-10 ms |
| object names (YOLO-World, DOWN) | GPU, ~10+ Hz | CPU, 2 threads, ~5 Hz |
| depth obstacle warning (FRONT) | on by default | off; flow-based warning only |
| red boxes, optical flow | CPU background threads (light) | same |

FP16 (half precision) is used only on cards where it is fast: compute capability 7.0 and up
(GTX 16xx, RTX 20xx and newer). GTX 9xx/10xx (Maxwell/Pascal) run FP16 at a tiny fraction of
FP32 speed, so they use FP32 automatically. `gs.py check` shows which one was picked.

GTX 9xx/10xx: recent PyTorch CUDA 12.8+ builds may no longer include these cards. If
`gs.py check` says CPU on a laptop that has one, install the PyTorch build for CUDA 12.6
(or older) from pytorch.org.

`denoise.gpu` and `obstacle.depth` can be set to `"off"` to force the CPU path.

## Live RF-noise cleanup (both cameras)

1. Undo the converter's 16:9: black side bars are cropped (or the stretch undone), back to 4:3 PAL.
2. Light field blend: removes interlace combing and line jitter.
3. 3x3 median: removes RF "sparkle" dots.
4. Motion-adaptive temporal filter: averages noise where the picture is still, passes moving
   areas straight through, so nothing smears. `denoise.temporal` (0..0.8) sets how strong.
5. Dropout repair: a frame wrecked by an RF burst (snow, torn sync) is replaced with the last
   clean frame for up to 0.15 s. The status shows `HOLD` while that happens.

## Red boxes: "something on the ground that doesn't match the ground" (both cameras)

Each frame, the local look of the ground is estimated with a large median filter (so it adapts
to grass, red soil, sand and shadows), and anything whose colour/brightness is far from it in
units of the frame's own noise is a candidate. A box has to persist for `persist_frames`
analysis cycles, which removes RF speckles. Tuning in `config.json > spotter`:

* `sensitivity` (default 3.2): lower = more boxes, higher = fewer.
* `min_area_frac` / `max_area_frac`: smallest/largest box as a fraction of the picture.
* `cameras.front.ignore_top_frac` (0.30): ignore the sky/horizon part of the front view.

Turn off the camera's own OSD text (Caddx menu) so the letters are not boxed. Tune it on your
practice field with real tools lying around; the defaults were tuned on simulated red soil.

## Obstacle warning (FRONT only)

A box in the top-right corner: `OBSTACLE AHEAD - TURN LEFT/RIGHT`, `OBSTACLE LEFT - KEEP RIGHT`,
or `STOP / BACK OFF`, with a red frame for the urgent ones.

* **Any CPU (always on):** optical flow in three columns (left/centre/right), but only in the
  band around the horizon, which is where things at the drone's own height appear. The
  horizon row comes from `camera_tilt_deg` (20 deg down) and the drone's pitch from telemetry.
  Expansion of the flow gives the time to contact; under `ttc_warn_s` (2 s) it warns and
  suggests the side with more room. It needs the drone to be moving (`min_speed_ms`), because a
  single camera cannot judge distance while hovering. `camera_vfov_deg` is 80, for the Jinjean B19's 2.1 mm lens on a 1/3"
  sensor (about 98 x 81 deg). Change it if you swap the lens.
* **NVIDIA GPU (optional):** Depth Anything V2 (small) also flags a region much closer than the
  rest of the view, which works while hovering too. Enable with `tools/download_models.py --depth`.

Treat it as an aid for the pilot, not a guarantee: thin poles, wires and plain walls give little
for a camera to track. The human spotter (Pilot B, who has line of sight) stays the primary safety net.

## Height in cm (DOWN only)

Big `NNN cm` in the corner (plus ft and the source, LIDAR/BARO), from the telemetry, for placing
the AA sensor in the 30 cm circle.

## Object names (DOWN, shown on the mission screen)

YOLO-World open-vocabulary detector, class list in `config.json > objects.classes`. NVIDIA GPU
~10 Hz, laptop CPU ~5 Hz at 480 px. It runs on the DOWN laptop, which sends the labelled picture
to the mission screen. The local DOWN screen keeps the red boxes instead.

## Freeze detection and auto-restart

A live analog picture is never identical from frame to frame, even when hovering or sitting on
the ground, because of RF noise. A frozen capture card or converter repeats the same pixels. So:

* no new frame for 1.5 s, or
* the picture change drops to ~0 (`static_diff`) for 1.5 s, or
* telemetry says the drone is clearly moving (speed > 0.6 m/s, rotation > 20 deg/s or climb >
  0.4 m/s) while the picture barely changes (`moving_diff`) for 1 s

means **frozen**: the capture device is closed and reopened automatically (about 0.5-1 s of
black), at most once every 3 s. Hovering with a similar-looking but noisy picture is **not**
treated as frozen. A flat blue or black picture (receiver/converter "no signal") shows
`NO SIGNAL` rather than restarting forever.

If the whole program stops or hangs, the supervisor restarts it within a few seconds. Logs are
in `flight_data/logs/`.

## Recording

Recording starts by itself when the drone arms and stops 5 s after it disarms:
`flight_data/video/<cam>_<time>.avi` (cleaned picture, without overlays) and
`<cam>_<time>_frames.csv` (telemetry for every frame). See section 7 for the PPT video.

## Two video links

Each camera has its own Zeus VTX and RC832H, and each receiver feeds its own capture card and
laptop, so both feeds are live at the same time. Put the two VTXs on channels far apart (for example
one near the bottom of the band and one near the top, at least ~80 MHz apart). Two 800 mW
transmitters a few cm apart on the same frame can swamp each other on neighbouring channels.
Mount the two VTX antennas as far apart as the frame allows. The freeze watchdog and `NO SIGNAL`
state work per laptop, so one link dropping doesn't affect the other.
