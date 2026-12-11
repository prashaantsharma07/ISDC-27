#include <Arduino.h>
#include <Wire.h>
#include <math.h>
#include <Adafruit_BME280.h>
#include <common/mavlink.h>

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

void setup()
{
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
