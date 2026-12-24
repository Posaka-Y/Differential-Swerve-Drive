#pragma once
#include <stdint.h>

// Little endian, additive log-only messages. Never used as control input.
enum {
    V3_DRIVE_TRACE=0x5a0, // + CAN unit 1..3
    V3_COUNTS=0x376, V3_ACCEL=0x377, V3_GYRO=0x378, V3_ODOM_TIMING=0x379
};
#pragma pack(push,1)
typedef struct {
    uint32_t ms, applied;
    float target_deg, target_rpm;
    int16_t demand[2], feedback[2], rotor_rpm[2];
    uint16_t rotor_angle[2];
    uint8_t temperature[2], age[2], tec[2], rec[2];
    int16_t steer_p, steer_i, steer_accel_ff, drive_p, drive_i, drive_accel_ff;
    uint16_t period_us, work_us, tx_fail, missed;
    uint8_t flags, bus;
    uint16_t errors;
} v3_drive_trace_t;
typedef struct {
    uint64_t us;
    uint16_t id;
    uint8_t dlc, data[64];
} v3_can_trace_t;
typedef struct {
    uint64_t us, epoch;
    uint32_t command, period_us, work_us, trace_drops, tx_losses, late_ticks;
    float vx, vy, yaw_rate;
    uint8_t staged, committed, permitted, mask;
    struct {
        int32_t steer_mdeg, rate_mdeg_s, accel_mdeg_s2, rpm_milli, rpm_milli_s;
        uint32_t sequence, applied, sample_us, errors;
        int32_t measured_steer_mdeg, measured_rate_mdeg_s, measured_rpm_milli;
    } wheel[3];
} v3_tick_trace_t;
typedef struct {
    uint64_t us, epoch;
    uint32_t command;
    uint16_t period_us, work_us;
    uint32_t trace_drops;
    uint8_t staged, committed, permitted, mask;
    struct {
        int32_t steer_mdeg, rate_mdeg_s, accel_mdeg_s2, rpm_milli, rpm_milli_s;
        uint32_t applied;
        int32_t measured_steer_mdeg, measured_rpm_milli;
    } wheel[3];
} v3_short_trace_t;
typedef struct {
    uint64_t us;
    uint32_t command, elapsed, gap, peak;
    uint16_t id;
    uint8_t reason, frame, count, slot;
    uint16_t reserved;
    uint32_t brp, bto, bcf, fqs, psr, ecr, bar;
} v3_tx_trace_t;
#pragma pack(pop)
#ifdef __cplusplus
static_assert(sizeof(v3_tx_trace_t)==60,"CAN3 trace layout");
static_assert(sizeof(v3_drive_trace_t)==64 && sizeof(v3_tick_trace_t)==200 && sizeof(v3_short_trace_t)==128,"trace layout");
#else
_Static_assert(sizeof(v3_drive_trace_t)==64,"trace layout");
#endif
