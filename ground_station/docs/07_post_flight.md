# 7. Post-flight video with flight data

The camera laptops record the cleaned video and a CSV with the telemetry of every frame (same
clock), so they are already in sync. For the PPT:

```
python tools/postprocess.py flight_data/video/down_20270201_101500.avi
python tools/postprocess.py VIDEO.avi --stabilize          # steadier picture (vidstab), good for the down cam
python tools/postprocess.py VIDEO.avi --strength 1.5        # heavier denoise (default 1.0)
python tools/postprocess.py VIDEO.avi --stills 5            # also a geotagged still every 5 s
python tools/postprocess.py VIDEO.avi --log 00000012.BIN    # merge the Pixhawk SD-card log
```

Output: `VIDEO_clean.mp4` (H.264, plays in PowerPoint) with elevation in ft and cm, a bar
against the 25 ft limit, mode, battery, GPS, attitude and the clock burned in, plus
`VIDEO_stills/still_NNNNN.jpg/.json` if asked.

Heavier than the live cleanup, because it is not real time: `hqdn3d` 3-D denoise, optional
two-pass stabilisation and a light sharpen.

## Merging a log

* `.tlog` from `flight_data/flights/...` (pilot laptop) or from QGC/Mission Planner: laptop clock, exact.
* ArduPilot `.BIN` from the SD card: times come from GPS (UTC). The laptop clocks should be roughly
  right (sync them to the internet the day before). The tool then fine-tunes the offset by matching
  the altitude curve in the log against the one recorded with the video and prints it; `--offset` overrides.
* `.ulg` (PX4) works the same way.
