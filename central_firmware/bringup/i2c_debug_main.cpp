#include <Arduino.h>
#include <Wire.h>

// I2C0 address-only diagnosis. No CAN/SPI, calibration, actuator or config TX.
// USB 'p' probes only the three established battery-monitor addresses once.
static uint32_t probes=0;
static void probe() {
    Serial.printf("{\"fw\":\"i2c-debug-0.1.0-dev.1\",\"type\":\"i2c_probe\",\"probe\":%lu,\"bus\":0,\"sda_pin\":18,\"scl_pin\":19,\"clock_hz\":100000,\"motor_en\":%d,\"results\":[",
        (unsigned long)++probes,digitalRead(2));
    const uint8_t addresses[]={0x45,0x44,0x41};
    for(unsigned i=0;i<3;++i) {
        Wire.beginTransmission(addresses[i]);uint8_t status=Wire.endTransmission();
        Serial.printf("%s{\"address\":%u,\"status\":%u,\"ack\":%s}",
            i?",":"",addresses[i],status,status==0?"true":"false");
    }
    Serial.println("]}");
}
void setup() {
    digitalWrite(2,LOW);pinMode(2,OUTPUT);
    digitalWrite(8,LOW);pinMode(8,OUTPUT);
    Serial.begin(115200);Wire.begin();Wire.setClock(100000);
}
void loop() {
    digitalWrite(2,LOW);digitalWrite(8,LOW);
    while(Serial.available())if(Serial.read()=='p')probe();
    static uint32_t logged=0;uint32_t now=millis();
    if(Serial&&now-logged>=500&&Serial.availableForWrite()>=256) {
        logged=now;
        Serial.printf("{\"fw\":\"i2c-debug-0.1.0-dev.1\",\"type\":\"state\",\"ms\":%lu,\"motor_en\":%d,\"can_enabled\":false,\"probes\":%lu}\n",
            (unsigned long)now,digitalRead(2),(unsigned long)probes);
    }
}
