#pragma once
#include "control/drive_jog.h"
#include "control/unit_controller.h"
typedef struct {
    unit_controller_t controller;
    unit_control_output_t output;
    bool active, used;
    uint8_t reason, profile;
    uint32_t started, duration, sequence, stop_window_ms;
    uint32_t segment_started, last_update_sequence;
    int32_t last_update_wheel, last_update_angle;
    float wheel_rpm, steer_target_deg;
    float steer_start_deg, steer_delta_deg, steer_duration, wheel_duration;
    float origin_steer_deg, wheel_start_rpm;
    float steer_reference_deg,wheel_accel_reference;
} drive_closed_t;
void drive_closed_init(drive_closed_t *s);
bool drive_closed_configure(drive_closed_t *s,uint8_t profile);
bool drive_closed_start(drive_closed_t *s, uint32_t now, uint32_t sequence,
                        int32_t wheel_milli, int32_t delta_mdeg, uint32_t duration,
                        const drive_jog_inputs_t *in);
bool drive_closed_retarget(drive_closed_t *s,uint32_t now,uint32_t sequence,
                          int32_t wheel_milli,int32_t offset_mdeg,
                          const drive_jog_inputs_t *in);
void drive_closed_stop(drive_closed_t *s, uint8_t reason);
void drive_closed_step(drive_closed_t *s, uint32_t now, uint32_t period_ms,
                       const drive_jog_inputs_t *in, int16_t *m1, int16_t *m2);
uint32_t drive_closed_selftest(void);
