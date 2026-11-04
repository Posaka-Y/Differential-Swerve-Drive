#include <Arduino.h>

// Input diagnosis only. No CAN, no enable commands, motor/coil enable stays LOW.
void setup() {
    digitalWrite(2, LOW);
    pinMode(2, OUTPUT);
    digitalWrite(8, LOW);
    pinMode(8, OUTPUT);
    pinMode(7, OUTPUT);
    for (uint8_t pin : {3, 6, 9, 32}) pinMode(pin, INPUT_PULLUP);
    Serial.begin(115200);
}

void loop() {
    digitalWrite(2, LOW);
    const uint32_t now = millis();
    digitalWrite(7, now % 1000 < 100);
    static uint32_t lastLog = 0, edges = 0;
    static int previous = -1;
    const int estop = digitalRead(3);
    if (previous != -1 && estop != previous) ++edges;
    previous = estop;
    if (now - lastLog >= 100 && Serial && Serial.availableForWrite() >= 256) {
        lastLog = now;
        Serial.printf("{\"fw\":\"estop_input_v1\",\"ms\":%lu,\"motor_en\":%d,"
                      "\"estop_n\":%d,\"edges\":%lu,\"rearm_n\":%d,"
                      "\"usb_fault_n\":%d,\"pwr_fault_n\":%d}\n",
                      (unsigned long)now, digitalRead(2), estop, (unsigned long)edges,
                      digitalRead(6), digitalRead(9), digitalRead(32));
    }
}
