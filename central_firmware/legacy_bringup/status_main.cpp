#include <Arduino.h>
#include <FlexCAN_T4.h>
#include <stdio.h>
#include "protocol/drive_can.h"

// Receive-only formal protocol integration. No CAN writes, ARM or RUN handler.
FlexCAN_T4FD<CAN3, RX_SIZE_256, TX_SIZE_16> driveCan;
drive_status_tracker_t units[3];
bool canReady = false;
uint32_t malformed = 0, ignored = 0, overruns = 0, skippedUsb = 0;

static const char *measurement(int32_t value, bool valid, char *buffer, size_t size) {
    if (!valid || value == INT32_MIN) return "null";
    snprintf(buffer, size, "%ld", static_cast<long>(value));
    return buffer;
}

void setup() {
    digitalWrite(2, LOW); pinMode(2, OUTPUT);
    digitalWrite(8, LOW); pinMode(8, OUTPUT);
    pinMode(7, OUTPUT);
    for (uint8_t pin : {3, 6, 9, 32}) pinMode(pin, INPUT_PULLUP);
    for (auto &unit : units) drive_status_tracker_init(&unit);
    Serial.begin(115200);
    driveCan.begin();
    CANFD_timings_t timing;
    timing.clock = CLK_24MHz; timing.baudrate = 1000000; timing.baudrateFD = 2000000;
    timing.sample = 75;
    canReady = driveCan.setBaudRate(timing);
    driveCan.setRegions(64);
    // Separate status mailboxes; polling never consumes another bus.
    driveCan.setMBFilter(REJECT_ALL);
    for (uint8_t i = 0; i < 3; ++i) {
        driveCan.setMB(static_cast<FLEXCAN_MAILBOX>(i), RX, STD);
        driveCan.setMBFilter(static_cast<FLEXCAN_MAILBOX>(i), DRIVE_STATUS_BASE + i + 1);
    }
}

void loop() {
    digitalWrite(2, LOW);
    const uint32_t now = micros();
    for (auto &unit : units) drive_status_tracker_poll(&unit, now);
    digitalWrite(7, millis() % 1000 < 100);
    CANFD_message_t rx;
    // Bound work per loop so a saturated bus cannot starve link expiry/USB.
    for (unsigned n = 0; canReady && n < 32 && driveCan.read(rx); ++n) {
        if (rx.flags.overrun) { ++overruns; continue; }
        if (rx.flags.extended || rx.id < DRIVE_STATUS_BASE + 1 || rx.id > DRIVE_STATUS_BASE + 3) {
            ++ignored; continue;
        }
        drive_can_frame_t wire;
        wire.id = rx.id; wire.length = rx.len; wire.fd = rx.edl; wire.brs = rx.brs;
        wire.extended = rx.flags.extended; wire.remote = false;
        if (rx.len > sizeof(wire.data)) { ++malformed; continue; }
        for (uint8_t i = 0; i < rx.len; ++i) wire.data[i] = rx.buf[i];
        const uint8_t id = rx.id - DRIVE_STATUS_BASE;
        if (!drive_status_tracker_accept(&units[id - 1], id, &wire, now)) ++malformed;
    }
    static uint32_t lastLog = 0;
    if (now - lastLog < 20000) return;
    lastLog = now;
    if (!Serial) return;
    for (uint8_t i = 0; i < 3; ++i) {
        auto &unit = units[i];
        const bool fresh = drive_status_tracker_fresh(&unit, now);
        const auto &v = unit.value;
        char angle[16], steer[16], wheel[16], m1[16], m2[16], age[16], voltage[16], temperature[16];
        if (unit.seen) snprintf(age, sizeof(age), "%lu", static_cast<unsigned long>((now - unit.received_at_us) / 1000));
        else snprintf(age, sizeof(age), "null");
        char line[768];
        const int length = snprintf(line, sizeof(line),
            "{\"schema\":1,\"type\":\"unit_status\",\"unit_id\":%u,\"seen\":%s,\"fresh\":%s,"
            "\"restart_required\":%s,\"age_ms\":%s,\"sequence\":%lu,\"unit_time_us\":%lu,"
            "\"steer_mdeg\":%s,\"steer_rpm_milli\":%s,\"wheel_rpm_milli\":%s,"
            "\"motor1_rpm_milli\":%s,\"motor2_rpm_milli\":%s,\"bus_voltage_mv\":%s,\"max_temperature_c\":%s,"
            "\"status_flags\":%u,\"error_flags\":%lu,\"received\":%lu,\"rejected\":%lu,\"motor_en\":0}\n",
            i+1, unit.seen ? "true":"false", fresh ? "true":"false",
            unit.restart_required ? "true":"false", age, static_cast<unsigned long>(v.sequence),
            static_cast<unsigned long>(v.unit_time_us),
            measurement(v.steer_mdeg,fresh,angle,sizeof(angle)), measurement(v.steer_rpm_milli,fresh,steer,sizeof(steer)),
            measurement(v.wheel_rpm_milli,fresh,wheel,sizeof(wheel)), measurement(v.motor1_rpm_milli,fresh,m1,sizeof(m1)),
            measurement(v.motor2_rpm_milli,fresh,m2,sizeof(m2)),
            measurement(v.bus_voltage_mv,fresh && v.bus_voltage_mv!=UINT16_MAX,voltage,sizeof(voltage)),
            measurement(v.max_temperature_c,fresh && v.max_temperature_c!=255,temperature,sizeof(temperature)),
            v.status_flags, static_cast<unsigned long>(v.error_flags),
            static_cast<unsigned long>(unit.received_count), static_cast<unsigned long>(unit.rejected_count));
        if (length > 0 && static_cast<size_t>(length) < sizeof(line) && Serial.availableForWrite() >= length)
            Serial.write(reinterpret_cast<const uint8_t *>(line), length);
        else ++skippedUsb;
    }
    static uint32_t lastHealth = 0;
    if (now - lastHealth >= 200000) {
        lastHealth = now;
        char line[384];
        int length = snprintf(line,sizeof(line),
            "{\"schema\":1,\"type\":\"central_status\",\"fw\":\"central_status_v1\",\"ms\":%lu,"
            "\"can_ready\":%s,\"motor_en\":%d,\"estop_n\":%d,\"rearm_n\":%d,\"usb_fault_n\":%d,\"pwr_fault_n\":%d,"
            "\"can_ecr\":%lu,\"malformed\":%lu,\"overruns\":%lu,\"usb_skipped\":%lu}\n",
            static_cast<unsigned long>(millis()),canReady?"true":"false",digitalRead(2),digitalRead(3),
            digitalRead(6),digitalRead(9),digitalRead(32),static_cast<unsigned long>(FLEXCANb_ECR(CAN3)),
            static_cast<unsigned long>(malformed),static_cast<unsigned long>(overruns),static_cast<unsigned long>(skippedUsb));
        if (length>0 && static_cast<size_t>(length)<sizeof(line) && Serial.availableForWrite()>=length)
            Serial.write(reinterpret_cast<const uint8_t *>(line),length);
        else ++skippedUsb;
    }
}
