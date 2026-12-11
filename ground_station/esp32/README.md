# TELEM3 sensor unit firmware (Seeed XIAO ESP32 + BME280 + MICS-6814)

`TelemSensors/TelemSensors.ino` is the team's firmware. Every 0.5 s it reads the three MICS-6814
gas channels and the BME280, and sends them to the Pixhawk's TELEM3 port as MAVLink
`NAMED_VALUE_FLOAT` messages (system id 42, component 191 = onboard computer). ArduPilot
forwards them down the 433 MHz link; the mission screen shows them, and they are logged with
every reading.

| Name | Meaning | Unit |
|---|---|---|
| GAS_CO / GAS_NO2 / GAS_NH3 | MICS-6814 channel, raw 12-bit ADC | counts (0-4095) |
| CO_MV / NO2_MV / NH3_MV | same channels as voltage | mV |
| BARO_P | BME280 pressure | hPa |
| BARO_T | BME280 temperature | deg C |
| BARO_H | BME280 humidity | % |

These names are already set in `config.json > sensors`. If you rename one in the sketch,
rename it there too (any other name still shows up on the mission screen, unlabelled).

## Wiring

| XIAO | goes to |
|---|---|
| D6 (TX) | Pixhawk TELEM3 **RX** |
| D7 (RX) | Pixhawk TELEM3 **TX** |
| GND | Pixhawk TELEM3 GND (must be shared) |
| D4 / D5 | BME280 SDA / SCL (address 0x76, or 0x77) |
| D0 / D1 / D2 | MICS-6814 NO2 / NH3 / CO analog outputs (keep below 3.3 V) |

Do not also connect TELEM3's 5 V if the XIAO is powered from USB.

## ArduPilot parameters (Pixhawk 6C)

On the Pixhawk 6C, **TELEM3 is SERIAL5** (SERIAL3 is the GPS1 port):

```
SERIAL5_PROTOCOL = 2      (MAVLink2)
SERIAL5_BAUD     = 115    (115200, same as PIXHAWK_BAUD in the sketch)
```

Write the parameters, then **reboot the Pixhawk**. Messages that have no target, like these,
are forwarded by ArduPilot to its other MAVLink ports, including TELEM1 (the 433 MHz radio)
and USB.

## Checking it

1. Arduino serial monitor (USB, 115200): readings every 0.5 s, and "BME280 detected".
2. Mission Planner > Ctrl+F > MAVLink Inspector: a **Vehicle 42** entry with NAMED_VALUE_FLOAT at
   about 18 Hz (9 values x 2 per second). Entries under Vehicle 255 are Mission Planner's own,
   not the sensor unit.
3. Ground station: the mission screen's sensor box fills in; `updated n s ago` stays at 0-1 s.

If there is no Vehicle 42: check SERIAL5 (not SERIAL3) and the baud, swap TX/RX, check the
shared GND, and reboot the Pixhawk after changing parameters.

## Build

Arduino IDE, board: your XIAO ESP32 variant (e.g. "XIAO_ESP32S3"). Libraries from the Library
Manager: "Adafruit BME280 Library" (+ "Adafruit Unified Sensor"), and a MAVLink C library that
provides `common/mavlink.h` (e.g. "MAVLink" by Oleg Kalachev).

Gas values are raw readings, not calibrated ppm: they are good for comparing zones. The
MICS-6814 heaters need about a minute after power-on to settle.
