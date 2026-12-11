/*
  TELEM3 sensor unit for the ISDC quad  (Seeed XIAO ESP32-S3 + BME280 + MICS-6814)

  Sends the readings to the Pixhawk's TELEM3 port as MAVLink NAMED_VALUE_FLOAT
  messages. ArduPilot forwards them down the 433 MHz telemetry link, and the
  ground station shows them in the mission screen's sensor box.

  Names sent (must match "sensors" in config.json):
    TEMP  degC   HUM  %   PRESS  hPa   BALT  m (BME280 altitude vs. power-on)
    CO    ppm    NO2  ppm  NH3  ppm   (MICS-6814, approximate: see notes)

  Wiring (XIAO ESP32-S3):
    BME280   SDA -> D4 (GPIO5), SCL -> D5 (GPIO6), VCC 3V3, GND
    MICS-6814 analog outputs (through a divider if the module runs at 5 V,
    the ESP32 pin must stay below 3.3 V):
             CO/RED -> D0 (GPIO1), NO2/OX -> D1 (GPIO2), NH3 -> D2 (GPIO3)
    Pixhawk TELEM3:  XIAO D6/TX (GPIO43) -> TELEM3 RX,  D7/RX (GPIO44) -> TELEM3 TX,  GND -> GND
                     (do NOT connect TELEM3 5 V if the XIAO is powered by USB)

  ArduPilot parameters (Mission Planner > Full Parameter List):
    SERIAL3_PROTOCOL = 2   (MAVLink2)
    SERIAL3_BAUD     = 57  (57600)
    then reboot the Pixhawk.

  Libraries: "Adafruit BME280 Library" (+ Adafruit Unified Sensor) from the Library Manager.
*/
#include <Wire.h>
#include <Adafruit_BME280.h>

// ---------------- settings
const uint32_t MAV_BAUD = 57600;
const int TX_PIN = 43, RX_PIN = 44;
const int SDA_PIN = 5, SCL_PIN = 6;
const int PIN_CO = 1, PIN_NO2 = 2, PIN_NH3 = 3;
const float ADC_VREF = 3.3f;
const float DIVIDER = 1.0f;          // set to 1.5 if you used a 10k/20k divider on a 5 V module
const float VCC_SENSOR = 5.0f;       // supply of the MICS-6814 load resistors
const float RL = 47000.0f;           // load resistor on your module (check its schematic)
const uint8_t SYSID = 1;             // same system as the Pixhawk
const uint8_t COMPID = 158;          // MAV_COMP_ID_PERIPHERAL
const uint32_t SEND_MS = 500;        // 2 readings per second
const uint32_t WARMUP_MS = 60000;    // R0 (clean-air baseline) is taken over the first minute

Adafruit_BME280 bme;
bool bmeOk = false;
float p0 = 0;                        // pressure at power-on (hPa) for relative altitude
float r0CO = 0, r0NO2 = 0, r0NH3 = 0;
uint32_t r0n = 0;
uint8_t seq = 0;

// ---------------- minimal MAVLink v1 (no library needed)
static void crcAcc(uint8_t b, uint16_t &crc) {
  uint8_t t = b ^ (uint8_t)(crc & 0xff);
  t ^= (t << 4);
  crc = (crc >> 8) ^ ((uint16_t)t << 8) ^ ((uint16_t)t << 3) ^ (t >> 4);
}

static void mavSend(uint8_t msgid, const uint8_t *payload, uint8_t len, uint8_t crcExtra) {
  uint8_t hdr[6] = {0xFE, len, seq++, SYSID, COMPID, msgid};
  uint16_t crc = 0xFFFF;
  for (int i = 1; i < 6; i++) crcAcc(hdr[i], crc);
  for (int i = 0; i < len; i++) crcAcc(payload[i], crc);
  crcAcc(crcExtra, crc);
  Serial1.write(hdr, 6);
  Serial1.write(payload, len);
  Serial1.write((uint8_t)(crc & 0xff));
  Serial1.write((uint8_t)(crc >> 8));
}

static void sendHeartbeat() {
  uint8_t p[9] = {0};                 // custom_mode(4)=0, type, autopilot, base_mode, status, version
  p[4] = 18;                          // MAV_TYPE_ONBOARD_CONTROLLER
  p[5] = 8;                           // MAV_AUTOPILOT_INVALID
  p[7] = 4;                           // MAV_STATE_ACTIVE
  p[8] = 3;
  mavSend(0, p, 9, 50);
}

static void sendValue(const char *name, float v) {
  uint8_t p[18] = {0};                // time_boot_ms(4), value(4), name[10]
  uint32_t t = millis();
  memcpy(p, &t, 4);
  memcpy(p + 4, &v, 4);
  strncpy((char *)p + 8, name, 10);
  mavSend(251, p, 18, 170);           // NAMED_VALUE_FLOAT
}

// ---------------- MICS-6814
static float readRs(int pin) {
  uint32_t mv = 0;
  for (int i = 0; i < 8; i++) mv += analogReadMilliVolts(pin);
  float v = (mv / 8.0f) / 1000.0f * DIVIDER;
  if (v < 0.01f) v = 0.01f;
  return RL * (VCC_SENSOR - v) / v;   // sensor resistance
}

void setup() {
  Serial.begin(115200);
  Serial1.begin(MAV_BAUD, SERIAL_8N1, RX_PIN, TX_PIN);
  Wire.begin(SDA_PIN, SCL_PIN);
  bmeOk = bme.begin(0x76) || bme.begin(0x77);
  if (bmeOk) p0 = bme.readPressure() / 100.0f;
  analogReadResolution(12);
  Serial.println(bmeOk ? "BME280 ok" : "BME280 NOT FOUND");
}

void loop() {
  static uint32_t lastSend = 0, lastHb = 0;
  uint32_t now = millis();
  if (now - lastHb >= 1000) { lastHb = now; sendHeartbeat(); }
  if (now - lastSend < SEND_MS) return;
  lastSend = now;

  float rsCO = readRs(PIN_CO), rsNO2 = readRs(PIN_NO2), rsNH3 = readRs(PIN_NH3);
  if (now < WARMUP_MS) {             // learn clean-air baseline while the heater warms up
    r0CO += rsCO; r0NO2 += rsNO2; r0NH3 += rsNH3; r0n++;
  }
  if (bmeOk) {
    float pr = bme.readPressure() / 100.0f;
    sendValue("TEMP", bme.readTemperature());
    sendValue("HUM", bme.readHumidity());
    sendValue("PRESS", pr);
    sendValue("BALT", 44330.0f * (1.0f - powf(pr / p0, 0.1903f)));
  }
  if (r0n > 0 && now >= WARMUP_MS) {
    // Approximate curves from the MICS-6814 datasheet (as used by the Seeed library).
    // Good for "more/less than before" comparisons, not lab-grade ppm.
    float rCO = rsCO / (r0CO / r0n), rNO2 = rsNO2 / (r0NO2 / r0n), rNH3 = rsNH3 / (r0NH3 / r0n);
    sendValue("CO", powf(rCO, -1.179f) * 4.385f);
    sendValue("NO2", powf(rNO2, 1.007f) / 6.855f);
    sendValue("NH3", powf(rNH3, -1.67f) / 1.47f);
  }
}
