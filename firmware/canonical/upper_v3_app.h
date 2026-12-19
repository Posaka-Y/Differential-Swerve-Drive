#pragma once
#include "upper_canonical_core.h"
#include "axis_servo.h"
#include "control/comm_loss.h"

typedef struct {
    void (*actuate)(bool enabled, int16_t z_mNm, int16_t r_mA, uint16_t pulse_us);
    bool (*send)(uint16_t id, const uint8_t data[8]);
} upper_io_t;
typedef struct {
    upper_io_t io;
    upper_core_t core;
    axis_servo_state z, r;
    upper_output_t output;
    can1_upper_goal_t goal;
    uint32_t received, last, homing_start, drops;
    loss_watch_t feedback;
    bool fresh;
} upper_app_t;

bool upper_app_init(upper_app_t *, upper_io_t, int16_t floor_01mm);
bool upper_rx(upper_app_t *, uint32_t ms, uint16_t id, const uint8_t *, uint8_t dlc);
void upper_tick(upper_app_t *, uint32_t ms, upper_feedback_t measured,
                float vz, float vr, bool feedback_valid);
