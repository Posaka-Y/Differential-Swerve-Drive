#include <Arduino.h>
#include "control/coil_bench.h"

CoilBench gate;
void setup() {
    digitalWrite(2, LOW); pinMode(2, OUTPUT);
    digitalWrite(8, LOW); pinMode(8, OUTPUT);
    pinMode(7, OUTPUT);
    for (uint8_t pin : {3,6,9,32}) pinMode(pin, INPUT_PULLUP);
    Serial.begin(115200);
}
void loop() {
    uint32_t now = millis();
    bool arm=false, stop=false;
    while (Serial.available()) {
        int c=Serial.read();
        if (c=='h') gate.heartbeat(now);
        if (c=='a') arm=true;
        if (c=='s') stop=true;
    }
    bool enabled=gate.update(now,digitalRead(3)==LOW,static_cast<bool>(Serial),
                             digitalRead(9)==HIGH && digitalRead(32)==HIGH,arm,stop);
    digitalWrite(2, enabled?HIGH:LOW);
    digitalWrite(8,enabled?HIGH:LOW);
    digitalWrite(7,now%1000<100);
    static uint32_t last=0;
    if (now-last>=50 && Serial && Serial.availableForWrite()>=256) {
        last=now;
        Serial.printf("{\"fw\":\"coil_bench_v1\",\"ms\":%lu,\"motor_en\":%d,\"estop_n\":%d,"
                      "\"used\":%d,\"reason\":%u,\"usb_fault_n\":%d,\"pwr_fault_n\":%d}\n",
                      (unsigned long)now,digitalRead(2),digitalRead(3),gate.used,gate.reason,
                      digitalRead(9),digitalRead(32));
    }
}
