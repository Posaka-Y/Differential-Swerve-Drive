#pragma once
#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif
enum {
    CAN1_ODOM_XY = 0x300, CAN1_ODOM_YAW, CAN1_ODOM_WHEELS, CAN1_IMU_COMPACT,
    CAN1_ODOM_TX_DIAG = 0x374, CAN1_ODOM_TX_FAULT = 0x375,
    CAN1_UPPER_GOAL = 0x380, CAN1_UPPER_STATE
};
enum {
    CAN1_TX_BUSY=1, CAN1_TX_BUS_STATE, CAN1_TX_ABORT, CAN1_TX_NEXT_SLOT,
    CAN1_TX_NO_RESULT, CAN1_TX_RETRY_LIMIT, CAN1_TX_LATE
};
typedef struct {
    uint16_t age_us;
    uint8_t sequence, detail; /* reason:4, retries:2, ID minus 0x300:2 */
    uint8_t tsr, esr, tec, rec;
} can1_tx_fault_t;
enum { CAN1_VALID = 1, CAN1_DEGRADED = 2, CAN1_BIAS_OK = 4, CAN1_STATIONARY = 8 };
enum { CAN1_ENABLE = 1, CAN1_HOME = 2, CAN1_ESTOP = 4 };
enum { CAN1_GRIP_HOLD, CAN1_GRIP_CLOSE, CAN1_GRIP_OPEN };

typedef struct {
    int16_t z_01mm, r_01mm, theta_01deg;
    uint8_t gripper_cmd, flags;
} can1_upper_goal_t;
typedef struct {
    int16_t z_01mm, r_01mm, theta_01deg;
    uint8_t limits_gripper, state_guard; /* low nibble limits, high nibble gripper */
} can1_upper_state_t;

/* One independent DLC 8 payload per ID. Wheels are signed rolling speeds
 * after count polarity. IMU is sensor frame, mm/s² and 0.01 deg/s. */
typedef union {
    struct { int32_t x_01mm, y_01mm; } xy;
    struct { int32_t yaw_mdeg; uint16_t t_ms_low16; uint8_t seq, flags; } yaw;
    struct { int16_t j4_vel_mm_s, j5_vel_mm_s, j6_vel_mm_s; uint8_t quality, seq; } wheels;
    struct { int16_t ax_mm_s2, ay_mm_s2, gz_001dps; uint16_t t_ms_low16; } imu;
    struct { uint16_t arbitration_lost, tx_errors, retries, drops; } tx_diag;
    can1_tx_fault_t tx_fault;
    can1_upper_goal_t goal;
    can1_upper_state_t state;
} can1_payload_t;

int16_t can1_sat16(int32_t value);
bool can1_encode(uint16_t id, const can1_payload_t *payload, uint8_t data[8]);
bool can1_decode(uint16_t id, const uint8_t *data, uint8_t dlc, can1_payload_t *payload);
#ifdef __cplusplus
}
#endif
