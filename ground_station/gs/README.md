# gs/ — the program

| File | Role |
|---|---|
| `net.py` | UDP heartbeats, ping and state between the four laptops |
| `telemetry.py` | telemetry hub on the pilot laptop: radio, QGC forwarding, pilot numbers, markers, flight logs |
| `web.py` | local web server for the pilot / mission screens (SSE live data, offline tiles, APIs) |
| `roles.py` | what each laptop runs, heartbeat files for the supervisor |
| `video.py` | capture thread (newest frame only), freeze watchdog, live RF denoise |
| `vision.py` | red-box spotter, obstacle warning, object names (YOLO-World), background workers |
| `camnode.py` | front/down camera laptop: display, overlays, stream to mission, recording, stills |
| `flightlog.py` | post-flight: load .tlog/.bin/.ulg/.csv, HUD drawing |
| `sim.py` | fake drone and fake PAL cameras for rehearsal |
| `check.py` | `python gs.py check` self-test |

`gs.py` runs each role under a supervisor that restarts it if it exits or its heartbeat file goes stale.
