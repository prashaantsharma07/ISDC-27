# TELEM3 sensor unit firmware (XIAO ESP32-S3 + BME280 + MICS-6814)

`TelemSensors/TelemSensors.ino` reads the BME280 (temperature, humidity, pressure, relative
altitude) and the three MICS-6814 channels (CO, NO2, NH3), and sends them twice a second to the
Pixhawk TELEM3 port as MAVLink `NAMED_VALUE_FLOAT` messages. It writes the MAVLink frames by
hand, so it needs no MAVLink library. The frame encoding was checked against pymavlink's parser.

* Wiring, pins and ArduPilot parameters are at the top of the sketch (`SERIAL3_PROTOCOL = 2`,
  `SERIAL3_BAUD = 57`).
* Arduino IDE: board "XIAO_ESP32S3", library "Adafruit BME280".
* Gas values are **approximate**: the sensor learns its clean-air baseline during the first
  minute after power-on (heater warm-up), so power it up in clean air. They are good for comparing
  zones, not as lab ppm. Check `RL` (load resistor) and `DIVIDER` against your module.
* If your unit already runs other firmware, tell the ground station its names in
  `config.json > sensors`, or switch it to NAMED_VALUE_FLOAT like this sketch.
