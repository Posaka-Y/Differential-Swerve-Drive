#pragma once
#include <stdint.h>
#include <stdbool.h>
typedef struct {
    uint64_t central_boot,epoch,node_boot;
    uint32_t sequence,applied_sequence,time_us;
    int32_t steer_mdeg,steer_rate_mdeg_s,wheel_rpm_milli,motor1_rpm_milli,motor2_rpm_milli;
    uint16_t flags,validity;
    uint32_t errors;
} drive_v2_state_t;
void drive_v2_encode_state(const drive_v2_state_t *state,uint8_t out[64]);
uint32_t drive_v2_selftest(void);
