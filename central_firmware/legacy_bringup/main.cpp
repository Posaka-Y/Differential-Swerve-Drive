#include <Arduino.h>
#include <FlexCAN_T4.h>

// Board GPIO numbers, not socket-pad numbers. Never arm motor power here.
constexpr uint8_t motorEnable = 2;
constexpr uint8_t inputs[] = {3, 6, 9, 32};
FlexCAN_T4<CAN3, RX_SIZE_256, TX_SIZE_16> driveCan;
uint32_t sent = 0, echoes = 0, heartbeat = 0, rejected = 0;
uint16_t echoMask = 0;
uint32_t nextSend = 0;
bool testActive = false, testUsed = false;

void setup() {
    digitalWrite(motorEnable, LOW);
    pinMode(motorEnable, OUTPUT);
    pinMode(7, OUTPUT);
    digitalWrite(8, LOW);
    pinMode(8, OUTPUT);
    for (auto pin : inputs) pinMode(pin, INPUT_PULLUP);
    Serial.begin(115200);
    driveCan.begin();
    driveCan.setBaudRate(1000000);
    driveCan.enableFIFO();
}

void loop() {
    digitalWrite(motorEnable, LOW);
    static uint32_t last = 0;
    const uint32_t now = millis();
    // One finite test per boot, explicitly triggered over USB. No motor IDs.
    while (Serial.available()) {
        if (Serial.read() == 't' && !testUsed) {
            testActive = testUsed = true;
            nextSend = now;
        }
    }
    if (testActive && static_cast<int32_t>(now - nextSend) >= 0) {
        CAN_message_t tx{};
        tx.id = 0x6e4;
        tx.len = 8;
        tx.buf[0] = static_cast<uint8_t>(sent);
        tx.buf[4] = 0xa5; tx.buf[5] = 0x5a;
        tx.buf[6] = 0xc3; tx.buf[7] = 0x3c;
        if (driveCan.write(tx)) ++sent;
        else { ++rejected; testActive = false; }
        nextSend = now + 100;
        if (sent >= 10) testActive = false;
    }
    CAN_message_t rx{};
    while (driveCan.read(rx)) {
        if (rx.flags.extended || rx.flags.remote) continue;
        if (rx.id == 0x6e6) ++heartbeat;
        if (rx.id == 0x6e5 && rx.len == 8 && rx.buf[0] < sent &&
            rx.buf[1] == 0 && rx.buf[2] == 0 && rx.buf[3] == 0 &&
            rx.buf[4] == 0xa5 && rx.buf[5] == 0x5a &&
            rx.buf[6] == 0xc3 && rx.buf[7] == 0x3c) {
            const uint16_t bit = 1u << rx.buf[0];
            if (!(echoMask & bit)) { echoMask |= bit; ++echoes; }
        }
    }
    digitalWrite(7, (now % 1000) < 100 ? HIGH : LOW);
    if (now - last >= 500) {
        last = now;
        if (Serial && Serial.availableForWrite() >= 256) {
            Serial.printf("{\"fw\":\"central_diag_v2\",\"ms\":%lu,\"motor_en\":%d,"
                          "\"estop_n\":%d,\"rearm_n\":%d,\"usb_fault_n\":%d,\"pwr_fault_n\":%d,"
                          "\"can_tx\":%lu,\"echo\":%lu,\"heartbeat\":%lu,\"tx_rejected\":%lu}\n",
                          static_cast<unsigned long>(now), digitalRead(motorEnable),
                          digitalRead(3), digitalRead(6), digitalRead(9), digitalRead(32),
                          (unsigned long)sent, (unsigned long)echoes,
                          (unsigned long)heartbeat, (unsigned long)rejected);
        }
    }
}
