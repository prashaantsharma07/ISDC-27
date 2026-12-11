# 6. Telemetry, QGroundControl / Mission Planner, TELEM3 sensor unit

## Radio

* Pixhawk 6C TELEM1 = YRRC 433 MHz air radio; the USB ground radio goes in the PILOT laptop.
* ArduPilot: `SERIAL1_PROTOCOL = 2` (MAVLink2), `SERIAL1_BAUD = 57` (57600, must match the radio's serial speed).
* The hub finds the radio by its USB chip (FTDI / CP210x / CH340). If it picks the wrong port,
  set `telemetry.device` to `COM5` (Windows) or `/dev/ttyUSB0` (Ubuntu).
* The hub asks ArduPilot for data streams itself, so it works with or without QGC open. It also
  shows radio RSSI (local/remote) if the radio sends RADIO_STATUS (SiK firmware does).

## Tuning and setup stay in Mission Planner

Nothing here changes parameters. For tuning, close the ground station on the pilot laptop
(or plug the Pixhawk in by USB) and use Mission Planner as usual.

## QGroundControl alongside

The hub forwards everything to UDP 14550 on the pilot laptop. QGC connects automatically
(Application Settings > Comm Links: leave "UDP" auto-connect on, and turn **off** auto-connect for
"SiK radio" / "USB" so QGC does not try to grab the COM port). QGC commands go back through the
hub to the drone. To also run QGC on the mission laptop, add `"192.168.50.2:14550"` to
`telemetry.qgc_forward`.

### About modifying QGC

QGC itself was not modified. Its Fly view can't show free markers, yaw relative to takeoff, or
the TELEM3 sensor values without a custom build (Qt 6 and its C++ toolchain on every laptop).
These screens give you those features, and QGC still runs next to them from the same
telemetry. In QGC you can still choose what its value bar shows: click the values panel and
pick e.g. altitude, distance to home and ground speed.

## TELEM3 sensor unit (MICS-6814 + BME280)

The ground station expects the unit to send MAVLink **NAMED_VALUE_FLOAT** messages to the
Pixhawk's TELEM3 port. ArduPilot forwards them down the 433 MHz link and the mission screen
shows them. Names (edit `config.json > sensors` to match whatever your unit sends):

| Name | Meaning | Unit |
|---|---|---|
| TEMP | temperature | deg C |
| HUM | relative humidity | % |
| PRESS | pressure | hPa |
| BALT | BME280 altitude since power-on | m |
| CO / NO2 / NH3 | MICS-6814 gases (approximate) | ppm |

ArduPilot: `SERIAL3_PROTOCOL = 2`, `SERIAL3_BAUD = 57`, reboot. A ready-made firmware for the
XIAO ESP32-S3 is in [esp32/](../esp32/README.md). Any other name the unit sends also shows up in the
box automatically.

## Flight logs on the pilot laptop

Each arming starts `flight_data/flights/<date_time>/` with `telemetry.tlog` (open in Mission
Planner or QGC to replay) and `state.csv` (the pilot numbers 5 times a second, plus sensors).
