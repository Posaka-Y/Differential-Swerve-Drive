#pragma once
#include "control/unit_controller.h"
#include "control/can_fault_policy.h"
#include "protocol/drive_v2.h"

typedef struct {
    void *ctx;
    bool (*send)(void *, uint16_t id, const void *data, uint8_t len);
    bool (*current)(void *, int16_t m1, int16_t m2);
} drive_io_t;
typedef struct {
    float steer_deg; // unwrapped from calibrated zero
    int16_t rpm1, rpm2; // rotor rpm
    bool calibrated, amt_ok, motors_ok;
    struct { uint8_t tec; bool passive, off; } bus[2];
} drive_sample_t;
typedef struct {
    drive_io_t io;
    uint8_t id;
    drive_v2_request_t session;
    drive_v2_trajectory_t staged, active;
    uint32_t prepared_ms, staged_ms, committed_ms, last_ms, samples, errors;
    float drive_accel_ff_gain;
    bool prepared, pending, committed, permitted, estop;
    can_fault_policy_t policy[2];
    unit_controller_t controller;
    unit_control_output_t output;
} drive_app_t;

#ifdef __cplusplus
extern "C" {
#endif
void drive_init(drive_app_t *, drive_io_t, uint8_t id, uint64_t boot);
/* Initialization only. Explicit offline candidate, never selected by drive_init. */
void drive_init_v2_tune(drive_app_t *, drive_io_t, uint8_t id, uint64_t boot);
void drive_rx(drive_app_t *, uint32_t ms, uint16_t id, const void *, uint8_t len);
void drive_tick(drive_app_t *, uint32_t ms, drive_sample_t sample);
bool drive_update_idle(const drive_app_t *);
#ifdef __cplusplus
}
#endif
