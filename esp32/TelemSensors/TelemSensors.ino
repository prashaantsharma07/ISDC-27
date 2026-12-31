#include <Arduino.h>
#include <Wire.h>
#include <math.h>
#include <Adafruit_BME280.h>
#include <MAVLink.h>
#include <ESP32Servo.h>

// ---------- EXISTING GAS SENSOR PINS ----------
constexpr uint8_t PIN_CO  = D2;
constexpr uint8_t PIN_NH3 = D1;
constexpr uint8_t PIN_NO2 = D0;

// ---------- BME280 I2C PINS ----------
constexpr uint8_t PIN_SDA = D4;
constexpr uint8_t PIN_SCL = D5;

// ---------- PIXHAWK TELEM3 UART ----------
// Pixhawk TX -> XIAO RX
// Pixhawk RX <- XIAO TX
constexpr int PIN_UART_RX = D7;
constexpr int PIN_UART_TX = D6;

constexpr uint32_t PIXHAWK_BAUD = 115200;
constexpr uint8_t MAV_SYS_ID = 42;
constexpr uint8_t MAV_COMP_ID = MAV_COMP_ID_ONBOARD_COMPUTER;

constexpr uint8_t BME_ADDR = 0x76;
constexpr uint32_t SEND_INTERVAL_MS = 500;

HardwareSerial &pixhawk = Serial1;
Adafruit_BME280 bme;

bool bmeOK = false;
uint32_t lastSend = 0;

// ---------- PAYLOAD SERVO (MG90S on D3, RC channel 8) ----------
// Channel 8 near 1000 = closed (0 deg), near 2000 = open (180 deg).
constexpr uint8_t PIN_SERVO = D3;
constexpr uint16_t RC_OPEN_US  = 1700;  // above this: open
constexpr uint16_t RC_CLOSE_US = 1300;  // below this: close. In between: stay as it is

// Pulses for the servo itself. An MG90S needs about 500-2400 us for 180 degrees;
// 1000-2000 us would only turn it about 90. If it buzzes at an end, move that
// value 50 us towards 1500. Swap the two if it turns the wrong way.
constexpr int SERVO_CLOSED_US = 500;
constexpr int SERVO_OPEN_US   = 2400;

constexpr uint8_t PIXHAWK_SYS_ID = 1;   // MAV_SYSID / SYSID_THISMAV on the Pixhawk

Servo payload;
bool seenClosed = false;  // the switch must be at CLOSED once after power-on
bool isOpen = false;
uint16_t rcValue = 0;
uint32_t lastRcMs = 0;

// Send one MAVLink NAMED_VALUE_FLOAT packet.
// The value is a measurement, not a flight-control command.
void sendNamedValue(const char *name, float value)
{
    if (!isfinite(value)) {
        return;
    }

    mavlink_message_t msg;

    mavlink_msg_named_value_float_pack(
        MAV_SYS_ID,
        MAV_COMP_ID,
        &msg,
        millis(),
        name,
        value
    );

    uint8_t packet[MAVLINK_MAX_PACKET_LEN];
    uint16_t packetLength =
        mavlink_msg_to_send_buffer(packet, &msg);

    pixhawk.write(packet, packetLength);
}

// Print the readings to the USB serial monitor.
void printReadings(
    int coRaw, int nh3Raw, int no2Raw,
    uint32_t coMv, uint32_t nh3Mv, uint32_t no2Mv
) {
    Serial.printf(
        "CO=%d (%lu mV) | NH3=%d (%lu mV) | "
        "NO2=%d (%lu mV)\n",
        coRaw, (unsigned long)coMv,
        nh3Raw, (unsigned long)nh3Mv,
        no2Raw, (unsigned long)no2Mv
    );
}

void sendMessage(const mavlink_message_t &msg)
{
    uint8_t packet[MAVLINK_MAX_PACKET_LEN];
    pixhawk.write(packet, mavlink_msg_to_send_buffer(packet, &msg));
}

// Tell the Pixhawk this port is alive, once per second.
void sendHeartbeatIfDue(uint32_t now)
{
    static uint32_t last = 0;
    if (now - last < 1000) {
        return;
    }
    last = now;

    mavlink_message_t msg;
    mavlink_msg_heartbeat_pack(
        MAV_SYS_ID, MAV_COMP_ID, &msg,
        MAV_TYPE_ONBOARD_CONTROLLER, MAV_AUTOPILOT_INVALID,
        0, 0, MAV_STATE_ACTIVE
    );
    sendMessage(msg);

    Serial.printf(
        "RC ch8=%u (%s) | servo %s\n",
        rcValue,
        lastRcMs && now - lastRcMs < 1000 ? "live" : "NO RC DATA",
        isOpen ? "OPEN" : "CLOSED"
    );
}

// Ask the Pixhawk for RC_CHANNELS at 10 Hz on this port. Repeated every 5 s,
// so it also works when the Pixhawk starts later or restarts.
void requestRcIfDue(uint32_t now)
{
    static uint32_t last = 0;
    if (now - last < 5000) {
        return;
    }
    last = now;

    mavlink_message_t msg;
    mavlink_msg_command_long_pack(
        MAV_SYS_ID, MAV_COMP_ID, &msg,
        PIXHAWK_SYS_ID, MAV_COMP_ID_AUTOPILOT1,
        MAV_CMD_SET_MESSAGE_INTERVAL, 0,
        MAVLINK_MSG_ID_RC_CHANNELS, 100000,  // which message, interval in us
        0, 0, 0, 0, 0
    );
    sendMessage(msg);
}

void updateServo(uint16_t rc)
{
    if (rc < 800 || rc > 2200) {  // 0 or 65535 = no value for this channel
        return;
    }
    rcValue = rc;
    lastRcMs = millis();

    if (rc < RC_CLOSE_US) {
        seenClosed = true;
        isOpen = false;
    } else if (rc > RC_OPEN_US && seenClosed) {
        isOpen = true;
    }
    payload.writeMicroseconds(isOpen ? SERVO_OPEN_US : SERVO_CLOSED_US);
}

// Without RC data nothing calls updateServo(), so the servo holds its position:
// a lost link never drops the payload.
void readPixhawk()
{
    mavlink_message_t msg;
    mavlink_status_t status;

    while (pixhawk.available()) {
        if (mavlink_parse_char(MAVLINK_COMM_1, (uint8_t)pixhawk.read(), &msg, &status)
            && msg.msgid == MAVLINK_MSG_ID_RC_CHANNELS
            && msg.sysid == PIXHAWK_SYS_ID) {
            updateServo(mavlink_msg_rc_channels_get_chan8_raw(&msg));
        }
    }
}

void setup()
{
    // First of all: hold the payload closed.
    payload.attach(PIN_SERVO, 500, 2500);
    payload.writeMicroseconds(SERVO_CLOSED_US);

    Serial.begin(115200);
    delay(800);

    Serial.println();
    Serial.println("XIAO -> Pixhawk TELEM3 sensor telemetry");

    // 12-bit ADC: counts are nominally 0-4095.
    analogReadResolution(12);

    analogSetPinAttenuation(PIN_CO, ADC_11db);
    analogSetPinAttenuation(PIN_NH3, ADC_11db);
    analogSetPinAttenuation(PIN_NO2, ADC_11db);

    // Start BME280 I2C.
    Wire.begin(PIN_SDA, PIN_SCL);

    bmeOK = bme.begin(BME_ADDR, &Wire);

    if (!bmeOK) {
        bmeOK = bme.begin(0x77, &Wire);
    }

    Serial.println(
        bmeOK ? "BME280 detected" :
                "BME280 not detected: check I2C wiring"
    );

    // Bigger receive buffer (must be set before begin()).
    pixhawk.setRxBufferSize(1024);

    // Start MAVLink UART to Pixhawk TELEM3.
    pixhawk.begin(
        PIXHAWK_BAUD,
        SERIAL_8N1,
        PIN_UART_RX,
        PIN_UART_TX
    );

    Serial.println("UART started at 115200 baud");
}

void loop()
{
    const uint32_t now = millis();

    readPixhawk();
    sendHeartbeatIfDue(now);
    requestRcIfDue(now);

    if (now - lastSend < SEND_INTERVAL_MS) {
        delay(2);
        return;
    }

    lastSend = now;

    // Read the three analog gas channels.
    const int coRaw  = analogRead(PIN_CO);
    const int nh3Raw = analogRead(PIN_NH3);
    const int no2Raw = analogRead(PIN_NO2);

    const uint32_t coMv  = analogReadMilliVolts(PIN_CO);
    const uint32_t nh3Mv = analogReadMilliVolts(PIN_NH3);
    const uint32_t no2Mv = analogReadMilliVolts(PIN_NO2);

    printReadings(
        coRaw, nh3Raw, no2Raw,
        coMv, nh3Mv, no2Mv
    );

    // Gas channel values: raw ADC counts.
    sendNamedValue("GAS_CO", (float)coRaw);
    sendNamedValue("GAS_NH3", (float)nh3Raw);
    sendNamedValue("GAS_NO2", (float)no2Raw);

    // Gas channel voltages: millivolts estimated by the ADC.
    sendNamedValue("CO_MV", (float)coMv);
    sendNamedValue("NH3_MV", (float)nh3Mv);
    sendNamedValue("NO2_MV", (float)no2Mv);

    if (bmeOK) {
        const float pressure =
            bme.readPressure() / 100.0f;
        const float temperature =
            bme.readTemperature();
        const float humidity =
            bme.readHumidity();

        Serial.printf(
            "BME280: P=%.2f hPa, T=%.2f C, RH=%.2f %%\n",
            pressure, temperature, humidity
        );

        sendNamedValue("BARO_P", pressure);
        sendNamedValue("BARO_T", temperature);
        sendNamedValue("BARO_H", humidity);
    }
}
