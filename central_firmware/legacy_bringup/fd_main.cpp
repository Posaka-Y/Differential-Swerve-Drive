#include <Arduino.h>
#include <FlexCAN_T4.h>

// Diagnostic only. Never enables motor power, never sends motor commands.
FlexCAN_T4FD<CAN3, RX_SIZE_256, TX_SIZE_16> driveCan;
constexpr uint8_t lengths[] = {8, 12, 16, 20, 24, 32, 48, 64};
constexpr uint32_t total = 80;
uint32_t sent = 0, echoes = 0, bad = 0, heartbeat = 0, rejected = 0;
uint32_t lastTx = 0, started = 0;
bool seen[total] = {}, active = false, used = false, ready = false;

uint8_t pattern(uint32_t sequence, uint32_t index) {
    return index == 0 ? sequence : (sequence * 37 + index * 13) & 255;
}

void setup() {
    digitalWrite(2, LOW); pinMode(2, OUTPUT);
    digitalWrite(8, LOW); pinMode(8, OUTPUT);
    pinMode(7, OUTPUT);
    for (uint8_t pin : {3, 6, 9, 32}) pinMode(pin, INPUT_PULLUP);
    Serial.begin(115200);
    driveCan.begin();
    CANFD_timings_t timing;
    timing.clock = CLK_24MHz;
    timing.baudrate = 1000000;
    timing.baudrateFD = 2000000;
    timing.sample = 75;
    ready = driveCan.setBaudRate(timing);
    driveCan.setRegions(64);
    driveCan.setMB(MB0, RX, STD);
    driveCan.setMB(MB1, RX, STD);
    driveCan.setMB(MB13, TX, STD);
}

void loop() {
    const uint32_t now = millis();
    digitalWrite(2, LOW);
    digitalWrite(7, now % 1000 < 100);
    while (Serial.available()) {
        if (Serial.read() == 't' && !used && ready) {
            used = active = true;
            started = now;
        }
    }
    CANFD_message_t rx;
    while (driveCan.read(rx)) {
        if (rx.flags.extended) continue;
        if (rx.id == 0x6e6) ++heartbeat;
        if (rx.id != 0x6e5) continue;
        uint32_t seq = rx.buf[0];
        bool valid = rx.edl && rx.brs && seq < sent &&
                     rx.len == lengths[seq % 8] && !rx.flags.overrun;
        for (uint32_t i = 0; valid && i < rx.len; ++i)
            valid = rx.buf[i] == pattern(seq, i);
        if (!valid) ++bad;
        else if (!seen[seq]) { seen[seq] = true; ++echoes; }
    }
    // Stop-and-wait: missing echo stops this test after 500 ms.
    if (active && sent != echoes && now - lastTx > 500) active = false;
    if (active && sent == echoes && now - lastTx >= 10) {
        if (sent == total) active = false;
        else {
            CANFD_message_t tx;
            tx.id = 0x6e4; tx.edl = true; tx.brs = true;
            tx.len = lengths[sent % 8];
            for (uint32_t i = 0; i < tx.len; ++i) tx.buf[i] = pattern(sent, i);
            if (driveCan.write(MB13, tx)) ++sent;
            else { ++rejected; active = false; }
            lastTx = now;
        }
    }
    static uint32_t lastLog = 0;
    if (now - lastLog >= 500 && Serial && Serial.availableForWrite() >= 256) {
        lastLog = now;
        Serial.printf("{\"fw\":\"central_fd_v1\",\"ms\":%lu,\"ready\":%d,\"motor_en\":%d,"
                      "\"sent\":%lu,\"echo\":%lu,\"bad\":%lu,\"heartbeat\":%lu,"
                      "\"rejected\":%lu,\"active\":%d,\"ecr\":%lu,\"esr1\":%lu}\n",
                      (unsigned long)now, ready, digitalRead(2), (unsigned long)sent,
                      (unsigned long)echoes, (unsigned long)bad, (unsigned long)heartbeat,
                      (unsigned long)rejected, active,
                      (unsigned long)FLEXCANb_ECR(CAN3), (unsigned long)FLEXCANb_ESR1(CAN3));
    }
}
