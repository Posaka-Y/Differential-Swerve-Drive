#include "upper_canonical_core.h"
#include "generated/robot_constants.h"
#include <string.h>

/* Firmware actuator frame: +Z up, +R extend (R_MIN = stowed switch, R_MAX = extended).
 * Note: URDF r_joint decreases on extend; ROS 2 / sim bridges map sign at the URDF boundary. */
#define Z_MIN ((int16_t)(DSD_UPPER_BODY_URDF_LIMITS_Z_M_0 * 10000))
#define Z_MAX ((int16_t)(DSD_UPPER_BODY_URDF_LIMITS_Z_M_1 * 10000))
#define R_MIN ((int16_t)(DSD_UPPER_BODY_URDF_LIMITS_R_M_0 * 10000))
#define R_MAX ((int16_t)(DSD_UPPER_BODY_URDF_LIMITS_R_M_1 * 10000))
#define T_MIN ((int16_t)(DSD_UPPER_BODY_URDF_LIMITS_THETA_DEG_0 * 10))
#define T_MAX ((int16_t)(DSD_UPPER_BODY_URDF_LIMITS_THETA_DEG_1 * 10))

static int16_t clamp(int16_t v, int16_t lo, int16_t hi)
{
    return v < lo ? lo : v > hi ? hi : v;
}

bool upper_init(upper_core_t *c, int16_t floor)
{
    *c = (upper_core_t){.floor_01mm = floor, .pulse_us = DSD_UPPER_BODY_J601_CLOSE_US,
                        .configured = floor > Z_MIN && floor <= Z_MAX};
    return c->configured;
}

upper_output_t upper_step(upper_core_t *c, const can1_upper_goal_t *g, upper_feedback_t m)
{
    static const char *const order[] = {DSD_UPPER_BODY_HOMING_ORDER_0,
        DSD_UPPER_BODY_HOMING_ORDER_1, DSD_UPPER_BODY_HOMING_ORDER_2};
    upper_output_t o = {m.z_01mm, m.r_01mm, m.theta_01deg, c->pulse_us, false,
                        {m.z_01mm, m.r_01mm, m.theta_01deg, m.limits, UPPER_IDLE}};
    const bool home = g && (g->flags & CAN1_HOME);
    const bool rising = home && !c->home_held;
    c->home_held = !g || home; // timeout requires a fresh release before rehoming
    if (!c->configured || !g || !(g->flags & CAN1_ENABLE) || (g->flags & CAN1_ESTOP) ||
        g->gripper_cmd > CAN1_GRIP_OPEN ||
        ((m.limits & UPPER_Z_MAX) && (m.limits & UPPER_Z_MIN)) ||
        ((m.limits & UPPER_R_MAX) && (m.limits & UPPER_R_MIN))) {
        c->phase = 0;
        c->homing = false;
        return o;
    }
    if (rising && !c->homing) {
        c->phase = 0;
        c->homing = true;
    }
    if (c->homing) {
        const char *axis = order[c->phase];
        uint8_t limit;
        if (!strcmp(axis, "Z_max")) limit = UPPER_Z_MAX;
        else if (!strcmp(axis, "R_min")) limit = UPPER_R_MIN;
        else if (!strcmp(axis, "Z_min")) limit = UPPER_Z_MIN;
        else return o;
        o.enabled = true;
        o.state.state_guard = UPPER_HOMING;
        if (limit == UPPER_Z_MIN && !(m.limits & UPPER_R_MIN)) {
            o.state.state_guard |= UPPER_GUARD;
        } else if (m.limits & limit) {
            if (++c->phase == sizeof order / sizeof *order) c->homing = false;
        } else if (limit == UPPER_R_MIN) o.r_01mm = R_MIN;
        else o.z_01mm = limit == UPPER_Z_MAX ? Z_MAX : Z_MIN;
    } else if (c->phase == sizeof order / sizeof *order) {
        o.state.state_guard = UPPER_READY;
        o.enabled = true;
        if (!home) {
            o.z_01mm = clamp(g->z_01mm,Z_MIN,Z_MAX);
            o.r_01mm = clamp(g->r_01mm,R_MIN,R_MAX);
            o.theta_01deg = clamp(g->theta_01deg,T_MIN,T_MAX);
            if (o.r_01mm > m.r_01mm && (m.z_01mm < c->floor_01mm || o.z_01mm < c->floor_01mm)) {
                o.r_01mm = m.r_01mm;
                o.state.state_guard |= UPPER_GUARD;
            }
            if (m.r_01mm > R_MIN && o.z_01mm < c->floor_01mm) {
                o.z_01mm = c->floor_01mm;
                o.state.state_guard |= UPPER_GUARD;
            }
            const int step = DSD_UPPER_BODY_J601_SLEW_US_PER_10MS;
            if (g->gripper_cmd != CAN1_GRIP_HOLD) {
                const int target = g->gripper_cmd == CAN1_GRIP_OPEN ?
                    DSD_UPPER_BODY_J601_OPEN_US : DSD_UPPER_BODY_J601_CLOSE_US;
                c->pulse_us += clamp(target-c->pulse_us,-step,step);
            }
        }
    }
    o.pulse_us = c->pulse_us;
    if (c->pulse_us == DSD_UPPER_BODY_J601_OPEN_US) o.state.limits_gripper |= CAN1_GRIP_OPEN << 4;
    if (c->pulse_us == DSD_UPPER_BODY_J601_CLOSE_US) o.state.limits_gripper |= CAN1_GRIP_CLOSE << 4;
    return o;
}
