#include "drive_bench.h"
#include "sensor_codec.h"

enum {
    RUNNING = 0, DONE = 1, TIMEOUT = 2, TELEMETRY_FAULT = 3, SEND_FAULT = 4,
    RPM_MILLI_TARGET = 10000, RPM_MILLI_LIMIT = 60000, MAX_DRIFT_MDEG = 5000,
};

static uint16_t get16(const uint8_t *p)
{
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static uint32_t get32(const uint8_t *p)
{
    return (uint32_t)get16(p) | ((uint32_t)get16(p + 2) << 16);
}

static uint64_t get64(const uint8_t *p)
{
    return (uint64_t)get32(p) | ((uint64_t)get32(p + 4) << 32);
}

static bool send(fdcan_frame_t *frame, uint16_t id, uint8_t size)
{
    frame->id = id;
    frame->dlc = size;
    frame->fd = true;
    frame->brs = true;
    return fdcan_send(FDCAN_BUS_C620, frame);
}

void drive_bench_start(drive_bench_t *bench, uint64_t host, bool motion, uint32_t now)
{
    *bench = (drive_bench_t){.host = host, .started = now, .last_send = now - 10,
                           .active = true, .motion = motion};
}

void drive_bench_stop(drive_bench_t *bench, uint8_t result)
{
    if (!bench->active) return;
    bench->active = false;
    bench->result = result;
    fdcan_frame_t frame = {0};
    (void)send(&frame, (0x680U + CENTRAL_V2_DRIVE_BENCH_UNIT), 0);
}

void drive_bench_receive(drive_bench_t *bench, const fdcan_frame_t *frame, uint32_t now)
{
    if (!bench->active || !frame->fd || !frame->brs || frame->extended || frame->remote) return;
    const uint8_t *p = frame->data;
    if (frame->id == (0x400U + CENTRAL_V2_DRIVE_BENCH_UNIT) && frame->dlc == 32 && get32(p + 8) == 0x4b498a81U &&
        get32(p + 12) == 2 && get32(p + 16) == 1 && p[20] == CENTRAL_V2_DRIVE_BENCH_UNIT && !get32(p + 24)) {
        bench->hello_node = get64(p);
    } else if (frame->id == (0x2b0U + CENTRAL_V2_DRIVE_BENCH_UNIT) && frame->dlc == 64) {
        const uint64_t boot = get64(p + 16);
        if (bench->node && boot != bench->node) {
            drive_bench_stop(bench, TELEMETRY_FAULT);
            return;
        }
        bench->node = boot;
        bench->angle = (int32_t)get32(p + 36);
        bench->wheel = (int32_t)get32(p + 44);
        bench->motor1 = (int32_t)get32(p + 48);
        bench->motor2 = (int32_t)get32(p + 52);
        bench->flags = get16(p + 56);
        bench->validity = get16(p + 58);
        bench->errors = get32(p + 60);
        bench->state_at = now;
        if (get64(p) == bench->host && get64(p + 8) == 1) bench->applied = get32(p + 28);
    } else if (frame->id == (0x420U + CENTRAL_V2_DRIVE_BENCH_UNIT) && frame->dlc == 48 && get64(p) == bench->host &&
               get64(p + 8) == 1 && get64(p + 16) == bench->node && get32(p + 24) == 1) {
        const uint32_t flags = get32(p + 28);
        bench->prepared = (flags & 1) != 0;
        if ((flags & 2) && !bench->permitted) {
            bench->ready = now;
            bench->permitted = true;
        } else if (!(flags & 2) && bench->permitted) {
            drive_bench_stop(bench, TELEMETRY_FAULT);
        }
    }
}

static bool magnitude_within(int32_t value, int32_t limit)
{
    return value >= -limit && value <= limit;
}

void drive_bench_poll(drive_bench_t *bench, uint32_t now)
{
    if (!bench->active) return;
    if (now - bench->started >= (bench->motion ? 2600U : 1500U)) {
        drive_bench_stop(bench, TIMEOUT);
        return;
    }
    if (bench->hello_node == 0 || bench->hello_node != bench->node) return;
    const bool valid = now - bench->state_at < 65 && !bench->errors &&
                       (bench->flags & 0x24) == 0x24 && (bench->validity & 1) &&
                       magnitude_within(bench->angle, 36000000);
    if (!valid || (bench->motion && (bench->validity & 31) != 31)) {
        if (bench->prepared || bench->permitted) drive_bench_stop(bench, TELEMETRY_FAULT);
        return;
    }
    if (bench->prepared && !magnitude_within(bench->angle - bench->hold, MAX_DRIFT_MDEG)) {
        drive_bench_stop(bench, TELEMETRY_FAULT);
        return;
    }
    if (bench->motion && (!magnitude_within(bench->wheel, RPM_MILLI_LIMIT) ||
        (!bench->permitted && (!magnitude_within(bench->motor1, 19000) ||
                              !magnitude_within(bench->motor2, 19000))))) {
        drive_bench_stop(bench, TELEMETRY_FAULT);
        return;
    }
    if (bench->permitted && now - bench->ready >= 800) {
        drive_bench_stop(bench, DONE);
        return;
    }
    if (now - bench->last_send < 10) return;
    bench->last_send = now;
    fdcan_frame_t frame = {0};
    sensor_put64(frame.data, bench->host);
    sensor_put64(frame.data + 8, 1);
    if (!bench->prepared) {
        if (bench->sequence != 0) {
            drive_bench_stop(bench, TELEMETRY_FAULT);
            return;
        }
        bench->hold = bench->angle;
        sensor_put64(frame.data + 16, bench->node);
        sensor_put32(frame.data + 24, 1);
        if (!send(&frame, (0x410U + CENTRAL_V2_DRIVE_BENCH_UNIT), 32)) drive_bench_stop(bench, SEND_FAULT);
        return;
    }
    if (!bench->motion && bench->applied >= 20) {
        drive_bench_stop(bench, DONE);
        return;
    }
    if (bench->sequence - bench->applied > 6) {
        drive_bench_stop(bench, TELEMETRY_FAULT);
        return;
    }
    const int32_t wheel = bench->permitted && now - bench->ready < 500 ? RPM_MILLI_TARGET : 0;
    sensor_put32(frame.data + 16, ++bench->sequence);
    sensor_put32(frame.data + 20, 20000);
    sensor_put32(frame.data + 24, (uint32_t)bench->hold);
    sensor_put32(frame.data + 36, (uint32_t)wheel);
    if (!send(&frame, (0x230U + CENTRAL_V2_DRIVE_BENCH_UNIT), 48)) {
        drive_bench_stop(bench, SEND_FAULT);
        return;
    }
    sensor_put32(frame.data + 20, now * 1000U);
    if (!send(&frame, 0x021U, 24)) {
        drive_bench_stop(bench, SEND_FAULT);
        return;
    }
    if (bench->motion && !bench->permitted && bench->applied >= 3 && (bench->sequence % 4) == 0) {
        sensor_put64(frame.data + 16, bench->node);
        sensor_put32(frame.data + 24, 1);
        sensor_put32(frame.data + 28, 1);
        if (!send(&frame, (0x430U + CENTRAL_V2_DRIVE_BENCH_UNIT), 32)) drive_bench_stop(bench, SEND_FAULT);
    }
}
