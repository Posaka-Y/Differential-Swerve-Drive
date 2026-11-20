#pragma once

#include "platform/fdcan_fd_bench.h"

typedef struct {
    uint64_t host, node, hello_node;
    uint32_t started, last_send, state_at, sequence, applied, ready;
    int32_t angle, hold, wheel, motor1, motor2;
    uint32_t errors;
    uint16_t flags, validity;
    uint8_t result;
    bool active, motion, prepared, permitted;
} drive_bench_t;

/* Fixed-unit diagnostic. The caller owns the isolated coil timer and hard stops. */
void drive_bench_start(drive_bench_t *bench, uint64_t host, bool motion, uint32_t now);
void drive_bench_receive(drive_bench_t *bench, const fdcan_frame_t *frame, uint32_t now);
void drive_bench_poll(drive_bench_t *bench, uint32_t now);
void drive_bench_stop(drive_bench_t *bench, uint8_t result);
