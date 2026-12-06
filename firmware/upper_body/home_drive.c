#include "home_drive.h"
#include <math.h>

static float clamp(float v, float limit)
{
    return fmaxf(-limit, fminf(v, limit));
}

bool home_drive_init(HomeDrive *d, const HomeDriveConfig cfg[HOME_AXES])
{
    if (!d || !cfg) return false;
    *d = (HomeDrive){0};
    d->home.phase = HOME_FAULT;
    d->input_fault = true;
    for (unsigned i = 0; i < HOME_AXES; ++i) {
        HomeDriveConfig m = cfg[i];
        if ((m.sign != 1 && m.sign != -1) || m.tx_id > 0x7ff || m.feedback_id > 0x7ff ||
            !isfinite(m.kp) || m.kp <= 0 || !isfinite(m.ki) || m.ki < 0 ||
            !isfinite(m.bias) || !isfinite(m.effort_limit) ||
            m.effort_limit <= 0 || fabsf(m.bias) > m.effort_limit) return false;
        if (i == HOME_R) {
            if (m.node < 1 || m.node > 8 || m.feedback_id != 0x200u+m.node ||
                m.tx_id != (m.node <= 4 ? 0x200u : 0x1ffu) || m.effort_limit > 10) return false;
        } else if (m.node != (m.tx_id & 15) || !isfinite(m.pmax) || m.pmax <= 0 ||
                   !isfinite(m.vmax) || m.vmax <= 0 || !isfinite(m.tmax) ||
                   m.effort_limit > m.tmax || m.effort_limit < m.tmax/2047.f) return false;
        for (unsigned j = 0; j < HOME_AXES; ++j) {
            if (m.tx_id == cfg[j].feedback_id || (j != i &&
                (m.tx_id == cfg[j].tx_id || m.feedback_id == cfg[j].feedback_id))) return false;
        }
        d->motor[i] = m;
    }
    d->home.phase = HOME_IDLE;
    d->input_fault = false;
    return true;
}

bool home_drive_receive(HomeDrive *d, const HomeCanFrame *f, uint32_t now)
{
    if (!d || !f || d->input_fault) return false;
    for (unsigned i = 0; i < HOME_AXES; ++i) {
        const HomeDriveConfig *m = &d->motor[i];
        if (m->feedback_id != f->id) continue;
        if (f->dlc != 8 || !home_feedback(&d->enc[i], i, m->sign, m->node,
                                           m->pmax, m->vmax, f->data, now)) {
            d->input_fault = true;
            arm_home_abort(&d->home);
            return false;
        }
    }
    return true;
}

static HomeCanFrame effort_frame(const HomeDriveConfig *m, enum HomeAxis axis, float effort,
                                 float low, float high)
{
    HomeCanFrame f = {.id=m->tx_id, .dlc=8};
    float shaft = m->sign*effort;
    if (axis == HOME_R) {
        unsigned slot = 2u*((m->node-1u)%4u);
        uint16_t ma = (uint16_t)(int16_t)(shaft*1000.f);
        f.data[slot] = (uint8_t)(ma >> 8);
        f.data[slot+1] = (uint8_t)ma;
    } else {
        /* MIT: Kp=Kd=0. The drive applies the quantized feedforward torque. */
        unsigned t = (unsigned)lroundf((shaft/m->tmax+1.f)*2047.5f);
        /* Round towards the interior even when zero or the gravity bias is
         * between codes. Respect the joint-direction bound for either wiring sign. */
        float shaft_low = m->sign > 0 ? low : -high;
        float shaft_high = m->sign > 0 ? high : -low;
        unsigned min_code = (unsigned)ceilf((shaft_low/m->tmax+1.f)*2047.5f);
        unsigned max_code = (unsigned)floorf((shaft_high/m->tmax+1.f)*2047.5f);
        if (t > max_code) t = max_code;
        if (t < min_code) t = min_code;
        f.data[0] = 0x80;
        f.data[2] = 0x80;
        f.data[6] = (uint8_t)(t >> 8);
        f.data[7] = (uint8_t)t;
    }
    return f;
}

bool home_drive_tick(HomeDrive *d, uint8_t contacts, bool permit, float dt,
                     uint32_t now, HomeCanFrame out[HOME_AXES])
{
    if (!d || !out) return false;
    for (unsigned i = 0; i < HOME_AXES; ++i) out[i] = (HomeCanFrame){0};
    if (d->input_fault) { arm_home_abort(&d->home); return false; }
    enum HomePhase previous = d->home.phase;
    bool starting = previous == HOME_SEARCH && !d->home.index && !d->home.elapsed;
    enum HomeAxis previous_axis = arm_home_axis(&d->home);
    if (starting) {
        for (unsigned i = 0; i < HOME_AXES; ++i) {
            d->integral[i] = 0;
            d->hold_position[i] = d->enc[i].joint;
        }
    }
    if (previous_axis < HOME_AXES) {
        for (unsigned i = 0; i < HOME_AXES; ++i) {
            if (i != previous_axis &&
                fabsf(d->enc[i].joint-d->hold_position[i]) > d->home.cfg[i].backoff) {
                arm_home_abort(&d->home);
                return false;
            }
        }
        d->hold_position[previous_axis] = d->enc[previous_axis].joint;
    }
    arm_home_step(&d->home, d->enc, contacts, permit, dt, now);
    if (d->home.phase == HOME_IDLE || d->home.phase == HOME_FAULT ||
        d->home.phase == HOME_DONE) return false;
    enum HomeAxis active = arm_home_axis(&d->home);
    for (unsigned i = 0; i < HOME_AXES; ++i) {
        const HomeDriveConfig *m = &d->motor[i];
        const HomeSettings *settings = &d->home.cfg[i];
        float hold_error = d->hold_position[i]-d->enc[i].joint;
        float hold_speed = (hold_error/settings->backoff)*settings->latch_speed;
        float ref = i == active ? d->home.command : clamp(hold_speed,settings->latch_speed);
        float err = ref-d->enc[i].joint_speed;
        if (previous != d->home.phase) d->integral[i] = 0;
        float candidate = clamp(d->integral[i] + m->ki*err*dt, m->effort_limit);
        float effort = m->bias + m->kp*err + candidate;
        if ((effort > m->effort_limit && err > 0) || (effort < -m->effort_limit && err < 0))
            effort = m->bias + m->kp*err + d->integral[i];
        else d->integral[i] = candidate;
        /* R joint positive is retract, which is switch 1. Inhibit effort
         * farther into a pressed stop, retaining braking/withdrawal effort. */
        unsigned positive = 2*i + (i == HOME_R ? 0u : 1u);
        bool block_positive = (contacts & (1u << positive)) != 0;
        bool block_negative = (contacts & (1u << (positive ^ 1u))) != 0;
        if (i == active && d->home.phase == HOME_CONFIRM) {
            if (i == HOME_THETA) block_negative = true;
            else block_positive = true;
        }
        /* Gravity acts even during debounce. Bound NET inward force: at a
         * vertical stop retain only the configured static-load compensation. */
        float support = i == HOME_Z ? m->bias : 0;
        float low = block_negative ? fminf(0, support) : -m->effort_limit;
        float high = block_positive ? fmaxf(0, support) : m->effort_limit;
        if (effort > high || effort < low) d->integral[i] = 0;
        effort = fminf(high,fmaxf(low,effort));
        out[i] = effort_frame(m, i, effort, low, high);
    }
    return true;
}

bool home_drive_plan_tip_near(const HomeDrive *drive, uint32_t now, float opening,
                         const float target[3], const ArmObstacle *near, unsigned count, ArmPath *path)
{
    if (!path) return false;
    path->count = 0;
    if (!drive || drive->input_fault) return false;
    ArmPose start = {.gripper = opening};
    float *position[] = {&start.theta, &start.z, &start.r};
    for (unsigned i = 0; i < HOME_AXES; ++i) {
        if (!arm_home_position(&drive->home, i, &drive->enc[i], now, position[i]))
            return false;
    }
    return arm_plan_tip_near(start, target, near, count, path);
}

bool home_drive_plan_tip(const HomeDrive *drive, uint32_t now, float opening,
                         const float target[3], ArmPath *path)
{
    return home_drive_plan_tip_near(drive, now, opening, target, 0, 0, path);
}
