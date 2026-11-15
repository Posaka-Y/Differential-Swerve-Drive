#include <Arduino.h>
#include <FlexCAN_T4.h>
#include "control/led_safety_link.h"

static FlexCAN_T4<CAN2, RX_SIZE_256, TX_SIZE_16> led;
static LedSafetyLink ledLink;
static void receiveLed(const CAN_message_t &m) {
    if (!m.flags.extended && !m.flags.remote && m.len == 8) ledLink.receive(millis(), m.id, m.buf);
}

// Input and CAN2 LED diagnosis only; motor/coil enable stays LOW.
void setup() {
    digitalWrite(2, LOW);
    pinMode(2, OUTPUT);
    digitalWrite(8, LOW);
    pinMode(8, OUTPUT);
    pinMode(7, OUTPUT);
    for (uint8_t pin : {3, 4, 5, 6, 9, 32}) pinMode(pin, INPUT_PULLUP);
    Serial.begin(115200);
    ledLink.power_off = true;
    ledLink.observe(digitalRead(3) == LOW, true);
    led.begin();
    led.setBaudRate(1000000);
    led.enableFIFO();
    led.setMB(MB8, TX, STD);
    led.onReceive(receiveLed);
    led.enableFIFOInterrupt();
}

void loop() {
    digitalWrite(2, LOW);
    digitalWrite(8, LOW);
    const uint32_t now = millis();
    digitalWrite(7, now % 1000 < 100);
    static uint32_t lastLog = 0, edges = 0;
    static int previous = -1;
    const int estop = digitalRead(3);
    bool clearDisplay = false;
    while (Serial.available()) if (Serial.read() == 'a') clearDisplay = true;
    ledLink.observe(estop == LOW, clearDisplay);
    led.events();
    LedSafetyLink::Frame frame;
    if (ledLink.next(now, frame) &&
        FLEXCAN_get_code(FLEXCANb_MBn_CS(CAN2, 8)) == FLEXCAN_MB_CODE_TX_INACTIVE) {
        CAN_message_t tx{};
        tx.id = frame.id; tx.len = 8; memcpy(tx.buf, frame.data, 8);
        if (led.write(MB8, tx)) ledLink.sent(now, frame);
    }
    if (previous != -1 && estop != previous) ++edges;
    previous = estop;
    if (now - lastLog >= 100 && Serial && Serial.availableForWrite() >= 256) {
        lastLog = now;
        Serial.printf("{\"led_fresh\":%d,\"led_status_count\":%lu,\"led_display\":%u,\"led_estop_latched\":%d}\n",
                      ledLink.fresh(now), (unsigned long)ledLink.received, ledLink.active_display, ledLink.estop_latched);
        Serial.printf("{\"fw\":\"estop_input_v5\",\"ms\":%lu,\"motor_en\":%d,"
                      "\"estop_n\":%d,\"edges\":%lu,\"rearm_n\":%d,"
                      "\"usb_fault_n\":%d,\"pwr_fault_n\":%d,\"aux1_n\":%d,\"aux2_n\":%d,\"pin3_mux\":%lu,\"pin3_output\":%d,\"pin3_raw\":%d}\n",
                      (unsigned long)now, digitalRead(2), estop, (unsigned long)edges,
                      digitalRead(6), digitalRead(9), digitalRead(32), digitalRead(4), digitalRead(5),
                      (unsigned long)CORE_PIN3_CONFIG, bool(CORE_PIN3_DDRREG & CORE_PIN3_BITMASK), bool(CORE_PIN3_PINREG & CORE_PIN3_BITMASK));
    }
}
