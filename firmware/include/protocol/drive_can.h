#pragma once
#include <stdbool.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

enum {
    DRIVE_ESTOP_ID = 0x010, DRIVE_COMMIT_ID = 0x020,
    DRIVE_TRAJECTORY_BASE = 0x130, DRIVE_STATUS_BASE = 0x1b0,
    DRIVE_TRAJECTORY_BYTES = 32, DRIVE_STATUS_BYTES = 48,
    DRIVE_TIMEOUT_US = 200000,
    DRIVE_ERROR_TRAJECTORY_MISSING = 1u << 9
};

typedef struct {
    uint32_t id;
    uint8_t length;
    bool extended, remote, fd, brs;
    uint8_t data[64];
} drive_can_frame_t;

typedef struct {
    uint32_t sequence, duration_us;
    int32_t steer_mdeg, steer_rate_mdeg_s, steer_accel_mdeg_s2;
    int32_t wheel_rpm_milli, wheel_accel_rpm_milli_s;
    uint32_t flags_reserved;
} drive_trajectory_t;

typedef struct {
    uint32_t sequence, unit_time_us;
    int32_t steer_mdeg, steer_rpm_milli, wheel_rpm_milli;
    int32_t motor1_rpm_milli, motor2_rpm_milli;
    int16_t steer_current, drive_current, steer_integral, drive_integral;
    uint16_t bus_voltage_mv;
    uint8_t max_temperature_c, planned_scale, hard_scale;
    uint16_t status_flags;
    uint32_t error_flags;
} drive_status_t;

bool drive_unit_id_valid(uint8_t unit_id);
bool drive_sequence_newer(uint32_t candidate, uint32_t reference);
bool drive_encode_trajectory(uint8_t unit_id, const drive_trajectory_t *value, drive_can_frame_t *frame);
bool drive_decode_trajectory(uint8_t unit_id, const drive_can_frame_t *frame, drive_trajectory_t *value);
void drive_encode_commit(uint32_t sequence, uint32_t controller_time_us, drive_can_frame_t *frame);
bool drive_encode_status(uint8_t unit_id, const drive_status_t *value, drive_can_frame_t *frame);
bool drive_decode_status(uint8_t unit_id, const drive_can_frame_t *frame, drive_status_t *value);

/* Central receive-only monitor. A backward node clock invalidates the stream
 * until explicit tracker re-init (future session handshake). Duplicates never
 * refresh the deadline. Timeout is latched until explicit tracker re-init.
 * Poll/fresh must be called regularly, less than one clock period apart.
 * No link status is a motion permission. */
typedef struct {
    drive_status_t value;
    uint32_t received_at_us, received_count, rejected_count;
    bool seen, restart_required, timed_out;
} drive_status_tracker_t;
void drive_status_tracker_init(drive_status_tracker_t *tracker);
bool drive_status_tracker_accept(drive_status_tracker_t *tracker, uint8_t unit_id,
                                const drive_can_frame_t *frame, uint32_t now_us);
void drive_status_tracker_poll(drive_status_tracker_t *tracker, uint32_t now_us);
bool drive_status_tracker_fresh(drive_status_tracker_t *tracker, uint32_t now_us);

typedef enum {
    DRIVE_IGNORED, DRIVE_REJECTED, DRIVE_STAGED, DRIVE_COMMITTED,
    DRIVE_MISSING, DRIVE_STOPPED
} drive_rx_result_t;

/* Pure protocol acceptance, NOT permission to move. Safety/enable checks remain
 * mandatory outside this object. No motor output, interpolation or auto re-arm.
 * Sequence high-water marks survive timeout/ESTOP; re-init is boot-only. */
typedef struct {
    uint8_t unit_id;
    bool pending_valid, active_valid, have_staged_sequence, have_commit_sequence;
    bool estop_latched, trajectory_missing;
    uint32_t staged_sequence, commit_sequence, pending_rx_us, active_rx_us;
    uint32_t applied_at_us, controller_time_us;
    drive_trajectory_t pending, active;
} drive_receiver_t;

void drive_receiver_init(drive_receiver_t *receiver, uint8_t unit_id);
void drive_receiver_poll(drive_receiver_t *receiver, uint32_t now_us);
drive_rx_result_t drive_receiver_accept(drive_receiver_t *receiver,
                                        const drive_can_frame_t *frame, uint32_t now_us);
#ifdef __cplusplus
}
#endif
