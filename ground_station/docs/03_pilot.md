# 3. Pilot screen

`python gs.py pilot` on the laptop with the radio, then `http://localhost:8080/pilot`
(opens by itself; F11 for full screen).

| Item | Where it comes from |
|---|---|
| **Elevation in ft and cm** | down rangefinder (`LIDAR`) while it is in range (below `use_rangefinder_below_m`, default 7 m), otherwise the EKF height above home (`BARO`). Turns amber at 22 ft and red at 25 ft, with a bar against the 25 ft limit (rulebook: elevation must be on the base-station screen at all times). |
| **Yaw from takeoff** | heading now minus the heading at the moment of arming, -180..+180 deg (+ = turned right). |
| **Distance home** | straight-line distance from the home/takeoff point (ArduPilot HOME_POSITION, or the position at arming), plus the bearing back home. |
| **Speed** | ground speed, m/s. Climb rate under the elevation. |
| **Battery** | % remaining as ArduPilot reports it (needs BATT_CAPACITY set), volts and amps. Red under 25 %. |
| **Warnings** | `PreArm: ...` and other messages from ArduPilot (e.g. "PreArm: GPS 1: Bad fix"), plus the ground station's own: TELEMETRY LOST, NO GPS FIX, BATTERY LOW, NEAR/OVER 25 FT, EKF NOT OK, WEAK TELEM SIGNAL. |
| **Flight mode / armed** | from the heartbeat (STABILIZE, ALT_HOLD, LOITER, LAND...). |
| **GPS** | fix type, satellites, HDOP, flight timer. Position in WGS84 decimal degrees. |
| **Map** | offline tiles; blue **H** = takeoff/home; red triangle = drone, pointing where it faces; red line = trail from takeoff to landing (cleared at the next arming); orange tags = your markers. |

## Markers

* **Right-click** on the map (long-press on a touchscreen), type a name (`Z1`, `cone`,
  `hammer`...). It appears on both the pilot and mission maps and is saved to
  `flight_data/markers.json`, so it survives restarts.
* Click a marker to delete it. "Clear markers" removes all.
* Markers are pins only. Nothing is ever sent to the drone.

"Follow drone" keeps the map centred on the drone; dragging the map turns it off.

## QGroundControl at the same time

The hub forwards every MAVLink packet to UDP 14550 on the pilot laptop, so QGC (or Mission
Planner: Connect > UDP > 14550) connects by itself and can still change modes, read
parameters, etc. Only one program can open the radio's COM port, so do **not** connect QGC
directly to the radio while the ground station runs. For tuning in Mission Planner, stop
the ground station (close its window) or connect over USB to the Pixhawk.
