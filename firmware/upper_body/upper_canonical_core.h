#pragma once
#include "protocol/can1_compact_v2b.h"

enum { UPPER_Z_MAX = 1, UPPER_R_MIN = 2, UPPER_Z_MIN = 4, UPPER_R_MAX = 8 };
enum { UPPER_IDLE, UPPER_HOMING, UPPER_READY, UPPER_GUARD = 0x80 };
typedef struct {
    int16_t z_01mm, r_01mm, theta_01deg;
    uint8_t limits; // normalized, set when asserted
} upper_feedback_t;
typedef struct {
    int16_t z_01mm, r_01mm, theta_01deg;
    uint16_t pulse_us;
    bool enabled;
    can1_upper_state_t state;
} upper_output_t;
typedef struct {
    int16_t floor_01mm;
    uint16_t pulse_us;
    uint8_t phase;
    bool configured, homing, home_held;
} upper_core_t;

bool upper_init(upper_core_t *core, int16_t clearance_01mm);
// Call every 10 ms with a fresh goal or NULL on timeout. Inhibit all
// actuator outputs unless enabled. No gripper movement during homing.
upper_output_t upper_step(upper_core_t *core, const can1_upper_goal_t *goal, upper_feedback_t measured);
