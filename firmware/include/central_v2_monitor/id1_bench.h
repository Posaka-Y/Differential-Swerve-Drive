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
} id1_bench_t;

/* Fixed ID1 diagnostic. The caller owns the isolated coil timer and hard stops. */
void id1_bench_start(id1_bench_t *bench, uint64_t host, bool motion, uint32_t now);
void id1_bench_receive(id1_bench_t *bench, const fdcan_frame_t *frame, uint32_t now);
void id1_bench_poll(id1_bench_t *bench, uint32_t now);
void id1_bench_stop(id1_bench_t *bench, uint8_t result);
