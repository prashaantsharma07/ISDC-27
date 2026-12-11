# ISDC 2027 ground station

Four laptops on a wired Ethernet switch, one job each, fully **offline**:

```
          433 MHz telemetry (YRRC)                5.8 GHz analog video (Zeus 800 mW)
   Pixhawk 6C ────────────────┐          Jinjean 5MP (front) ─┐      Caddx Ratel 2 (down)
     TELEM1 = radio           │                                └─ VTX ─┘
     TELEM3 = sensor unit     │                          RC832H ─> AV-to-HDMI ─> USB capture
                              v                                 │              │
                      ┌──────────────┐                  ┌───────────────┐ ┌───────────────┐
                      │   PILOT      │                  │  FRONT CAM    │ │  DOWN CAM     │
                      │ telemetry hub│                  │ denoise, red  │ │ denoise, red  │
                      │ pilot screen │                  │ boxes, obstacle││ boxes, height │
                      │ (+ QGC)      │                  │ warning, rec  │ │ cm, object    │
                      └──────┬───────┘                  └──────┬────────┘ │ names, rec    │
                             │        wired Ethernet switch    │          └──────┬────────┘
                      ───────┴────────────────┬────────────────┴─────────────────┴──────
                                              │
                                      ┌───────┴──────┐
                                      │   MISSION    │  sensors, readings log, map with
                                      │   screen     │  takeoff + markers, down cam in a
                                      └──────────────┘  corner with object names -> PPT
```

| Laptop | Runs | Hardware plugged in |
|---|---|---|
| PILOT | `python gs.py pilot` | 433 MHz USB telemetry radio |
| MISSION | `python gs.py mission` | nothing |
| FRONT | `python gs.py front` | capture card of the receiver showing the front camera |
| DOWN | `python gs.py down` | capture card of the receiver showing the down camera (NVIDIA GPU preferred) |

Each program restarts itself if it crashes, hangs, or if its video feed freezes, and every
screen shows whether the other three laptops, the telemetry link and both camera feeds are alive.
It never sends the drone anywhere: markers are only pins on the map (ISDC: no autonomous flight).

## Sections

1. [Overview and network setup](docs/01_network.md)
2. [Installing on each laptop (Windows or Ubuntu)](docs/02_install.md)
3. [Pilot screen](docs/03_pilot.md)
4. [Mission screen](docs/04_mission.md)
5. [Camera laptops: denoise, red boxes, obstacle warning, freeze recovery](docs/05_cameras.md)
6. [Telemetry, QGroundControl / Mission Planner, TELEM3 sensor unit](docs/06_telemetry.md)
7. [Post-flight video with flight data](docs/07_post_flight.md)
8. [Rehearsal on one computer with a fake drone](docs/08_rehearsal.md)
9. [Competition-day checklist](docs/09_checklist.md)
10. [ESP32 TELEM3 sensor sketch](esp32/README.md)

## Folder map

```
gs.py              start any role, self-check, fake drone
config.json        IPs, ports, camera devices, sensor names, tuning (one file for all laptops)
config_local.json  everything on one computer with simulated drone + cameras
gs/                the program (see gs/README.md)
web/               pilot and mission screens (HTML/JS, Leaflet bundled, works offline)
tools/             download models + map tiles once online; post-flight video tool
autostart/         start at login on Windows / Ubuntu
esp32/             TELEM3 sensor unit firmware (MAVLink NAMED_VALUE_FLOAT)
flight_data/       created at run time: flights, videos, detections, readings, logs
```
