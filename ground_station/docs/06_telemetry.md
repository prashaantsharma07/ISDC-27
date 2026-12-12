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

## No data on the pilot screen?

The red warning says why (radio not found, another program has the port open, garbled data,
wrong system ID, no data at all). To test the link on its own, stop the Pilot role and close
QGC/Telemetry, then:

```
.venv/bin/python tools/link_test.py                 # or: tools/link_test.py /dev/ttyUSB0 57600
```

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
| GAS_CO / GAS_NO2 / GAS_NH3 | MICS-6814 channel, raw 12-bit ADC | counts |
| CO_MV / NO2_MV / NH3_MV | same channels as voltage | mV |
| BARO_P / BARO_T / BARO_H | BME280 pressure / temperature / humidity | hPa / deg C / % |
| BALT | worked out by the ground station from BARO_P; 0 at the take-off spot (re-zeroed at arming) | m |

ArduPilot on the Pixhawk 6C: TELEM3 is **SERIAL5**: `SERIAL5_PROTOCOL = 2`,
`SERIAL5_BAUD = 115` (the firmware runs at 115200), then reboot. The firmware, wiring and a
step-by-step check are in [esp32/](../esp32/README.md). Any other name the unit sends also shows
up in the box automatically. NAMED_VALUE messages from a ground station (system 255, e.g.
Mission Planner's own) are ignored.

## Flight logs on the pilot laptop

Each arming starts `flight_data/flights/<date_time>/` with `telemetry.tlog` (open in Mission
Planner or QGC to replay) and `state.csv` (the pilot numbers 5 times a second, plus sensors).
