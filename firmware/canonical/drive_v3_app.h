#pragma once
#include "control/unit_controller.h"
#include "control/rotor_observer.h"
#include "control/can_fault_policy.h"
#include "protocol/drive_v2.h"

enum {
    DRIVE_ERR_INIT_MOTION = 1u<<0, DRIVE_ERR_AMT = 1u<<1,
    DRIVE_ERR_MOTORS = 1u<<2, DRIVE_ERR_CAL = 1u<<3,
    DRIVE_ERR_LIMITS = 1u<<4, DRIVE_ERR_MISSING = 1u<<9,
    DRIVE_ERR_TIMEOUT = 1u<<10, DRIVE_ERR_BUS = 1u<<11
};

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
#ifdef __cplusplus
    uint16_t rotor[2]{};
    int16_t actual_current[2]{};
    bool rotor_updated[2]{};
#else
    uint16_t rotor[2];
    int16_t actual_current[2];
    bool rotor_updated[2];
#endif
} drive_sample_t;
typedef struct {
    drive_io_t io;
    rotor_observer_t observer[2];
    uint8_t temperature[2];
    bool motor_stale;
    uint8_t id;
    drive_v2_request_t session;
    drive_v2_trajectory_t staged, active;
    uint32_t prepared_ms, staged_ms, committed_ms, last_ms, samples, errors;
    float drive_accel_ff_gain;
    float angle, steer_target;
    uint32_t angle_ms;
    bool angle_known, c620_recovering, braking, rejoin, local_stop;
    bool prepared, pending, committed, permitted, estop;
    bool idle_c620_event; // report once in STATE, separate from latched faults
    can_fault_policy_t policy[2];
    unit_controller_t controller;
    unit_control_output_t output;
} drive_app_t;

#ifdef __cplusplus
extern "C" {
#endif
typedef struct {
    bool enabled;
    float enter_deg;          /* enter stationary deadband below this |angle error| */
    float exit_deg;           /* exit deadband above this |angle error| (hysteresis) */
    uint16_t settle_ticks;    /* quiet ticks (<3 rpm) required before latching */
    float steer_ff_width_rpm; /* smoothstep width for friction FF outside deadband */
} drive_stationary_deadband_config_t;

void drive_init(drive_app_t *, drive_io_t, uint8_t id, uint64_t boot);
void drive_apply_stationary_deadband(drive_app_t *, const drive_stationary_deadband_config_t *);
void drive_rx(drive_app_t *, uint32_t ms, uint16_t id, const void *, uint8_t len);
void drive_tick(drive_app_t *, uint32_t ms, drive_sample_t sample);
bool drive_update_idle(const drive_app_t *);
#ifdef __cplusplus
}
#endif
