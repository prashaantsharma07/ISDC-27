# TELEM3 sensor unit firmware (Seeed XIAO ESP32 + BME280 + MICS-6814)

`TelemSensors/TelemSensors.ino` is the team's firmware. Every 0.5 s it reads the three MICS-6814
gas channels and the BME280, and sends them to the Pixhawk's TELEM3 port as MAVLink
`NAMED_VALUE_FLOAT` messages (system id 42, component 191 = onboard computer). ArduPilot
forwards them down the 433 MHz link; the MAVLink Inspector in Telemetry (Analyze Tools) shows them.

| Name | Meaning | Unit |
|---|---|---|
| GAS_CO / GAS_NO2 / GAS_NH3 | MICS-6814 channel, raw 12-bit ADC | counts (0-4095) |
| CO_MV / NO2_MV / NH3_MV | same channels as voltage | mV |
| BARO_P | BME280 pressure | hPa |
| BARO_T | BME280 temperature | deg C |
| BARO_H | BME280 humidity | % |

It also moves the **payload servo** (MG90S on D3) from RC channel 8, which it reads from the Pixhawk:

| Channel 8 | Servo |
|---|---|
| below 1300 (switch at 1000) | closed, 0 deg (500 us) |
| above 1700 (switch at 2000) | open, 180 deg (2400 us) |
| in between, or no RC data | stays where it is |

After power-on the servo is closed, and it only opens once the switch has been at 1000. Set channel 8 to 1000 in the
FlySky receiver's own failsafe too: the sketch cannot tell a failsafe value from a real one.

## Wiring

| XIAO | goes to |
|---|---|
| D6 (TX) | Pixhawk TELEM3 **RX** |
| D7 (RX) | Pixhawk TELEM3 **TX** (needed for the servo) |
| GND | Pixhawk TELEM3 GND (must be shared) |
| D4 / D5 | BME280 SDA / SCL (address 0x76, or 0x77) |
| D3 | MG90S signal (orange). Red to a separate 5 V supply (BEC), brown to its GND **and** the XIAO GND |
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
2. Telemetry > Analyze Tools > MAVLink Inspector (or Mission Planner > Ctrl+F): a **Vehicle 42** entry with NAMED_VALUE_FLOAT at
   about 18 Hz (9 values x 2 per second). Entries under Vehicle 255 are Mission Planner's own,
   not the sensor unit.

If there is no Vehicle 42: check SERIAL5 (not SERIAL3) and the baud, swap TX/RX, check the
shared GND, and reboot the Pixhawk after changing parameters.

## Build

Arduino IDE, board: your XIAO ESP32 variant (e.g. "XIAO_ESP32S3"). Libraries from the Library
Manager: "Adafruit BME280 Library" (+ "Adafruit Unified Sensor"), "ESP32Servo", and "MAVLink" by Oleg Kalachev.

Gas values are raw readings, not calibrated ppm: they are good for comparing zones. The
MICS-6814 heaters need about a minute after power-on to settle.
