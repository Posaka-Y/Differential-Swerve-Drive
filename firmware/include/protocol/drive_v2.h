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
/* DATA_MODEL_V2, little endian. Handshake uses the local drive_rc
 * 0x41x/42x/43x bench allocation pending wire registry assignment. */
enum {
    V2_ESTOP = 0x010, V2_COMMIT = 0x021, V2_TRAJECTORY = 0x230, V2_STATE = 0x2b0,
    V2_CURRENT = 0x2d0,
    V2_PREPARE = 0x410, V2_READY = 0x420, V2_PERMISSION = 0x430,
    V2_OUTPUT = 1, V2_FRESH = 2, V2_AMT = 4, V2_MOTORS = 24, V2_CAL = 32,
    V2_STOPPED = 64, V2_MISSING = 128
};
typedef struct {
    uint64_t central_boot, epoch;
    uint32_t sequence, duration_us;
    int32_t steer_mdeg, steer_rate_mdeg_s, steer_accel_mdeg_s2;
    int32_t wheel_rpm_milli, wheel_accel_rpm_milli_s;
    uint32_t reserved;
} drive_v2_trajectory_t;
typedef struct {
    uint64_t central_boot, epoch;
    uint32_t sequence, time_us;
} drive_v2_commit_t;
typedef struct {
    uint64_t central_boot, epoch, node_boot;
    uint32_t request, flags;
} drive_v2_request_t;
typedef struct {
    drive_v2_request_t session;
    uint32_t staged, applied, reserved[2];
} drive_v2_ready_t;
typedef struct {
    int16_t cmd_m1_raw, cmd_m2_raw;
    int16_t act_m1_raw, act_m2_raw;
    uint16_t rotor1, rotor2;
    uint32_t time_us;
} drive_v2_current_t;
#ifdef __cplusplus
static_assert(sizeof(drive_v2_current_t) == 16, "CURRENT wire size");
#else
_Static_assert(sizeof(drive_v2_current_t) == 16, "CURRENT wire size");
#endif
#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error drive_v2 requires little endian
#endif
#ifdef __cplusplus
extern "C" {
#endif
void drive_v2_encode_state(const drive_v2_state_t *state,uint8_t out[64]);
uint32_t drive_v2_selftest(void);
#ifdef __cplusplus
}
#endif
