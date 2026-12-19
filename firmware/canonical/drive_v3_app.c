#include "drive_v3_app.h"
#include "config/unit_control_defaults.h"
#include "generated/robot_constants.h"
#include <math.h>
#include <string.h>

enum { LEASE = DSD_SAFETY_LIMITS_COMMIT_LEASE_MS, MISSING = 1<<9, TIMEOUT = 1<<10, BUS = 1<<11 };

void drive_init(drive_app_t *a, drive_io_t io, uint8_t id, uint64_t boot)
{
    *a = (drive_app_t){.io=io, .id=id, .session.node_boot=boot, .drive_accel_ff_gain=2.0f};
    unit_controller_config_t cfg = unit_controller_bench_defaults;
    /* Deployed V3 (3742ebea) uses the larger integral cap on BOTH modes. */
    cfg.steer_max_rpm = 90.0f;
    cfg.steer_accel_rpm_per_s = 480.0f;
    cfg.mode_integral_limit = 2400.0f;
    cfg.drive_onset_integral_clamp_current = 1200.0f;
    unit_controller_init(&a->controller, &cfg);
}

void drive_init_v2_tune(drive_app_t *a, drive_io_t io, uint8_t id, uint64_t boot)
{
    drive_init(a, io, id, boot);
    /* cbc11e52, drive_closed profile 11 + drive_rc dev16. Keep V3's
     * profiled reference and one analytic acceleration FF from the wire. */
    unit_controller_t *u = &a->controller;
    unit_controller_config_t *c = &u->config;
    c->wheel_accel_rpm_per_s = 2000;
    c->mode_integral_limit = 1200;
    c->drive_mode_integral_limit = 2400;
    c->drive_mode_kp = 90;
    c->drive_mode_ki = 100;
    c->drive_integral_floor_current = 0;
    c->drive_coulomb_ff_current = 450;
    c->drive_coulomb_ff_softsign_mode_rpm = 3;
    c->drive_viscous_ff_current_per_mode_rpm = 6;
    c->drive_stuck_ki_multiplier = 8;
    c->steer_position_friction_gain = 0;
    c->angle_kp_rpm_per_deg = 5.5f;
    c->moving_angle_kp_rpm_per_deg = 4.9f;
    c->steer_mode_kp = 92;
    c->steer_brake_kp_multiplier = 1.35f;
    c->steer_accel_ff_current_per_mode_rpm_per_s = 1;
    c->steer_decel_ff_current_per_mode_rpm_per_s = 1;
    unit_controller_set_uniform_steer_gain_schedule(u);
    for (unsigned i = 1; i < UNIT_STEER_GAIN_KNOT_COUNT; ++i)
        u->steer_gain_knots[i].mode_kp *= 1.4f;
}

static void inhibit(drive_app_t *a, uint32_t reason)
{
    if (a->permitted) a->io.current(a->io.ctx,0,0);
    a->errors |= reason;
    a->prepared = a->permitted = a->pending = a->committed = false;
    unit_controller_reset(&a->controller);
    a->output = (unit_control_output_t){0};
}

static bool newer(uint32_t n, uint32_t old)
{
    return n != old && n-old < 0x80000000u;
}

bool drive_update_idle(const drive_app_t *a)
{
    return !a->prepared && !a->permitted && !a->pending && !a->committed &&
           !a->output.motor1_current && !a->output.motor2_current;
}

static bool expired(drive_app_t *a, uint32_t ms)
{
    return a->permitted ? ms-a->committed_ms >= LEASE : ms-a->prepared_ms >= 2000;
}

void drive_rx(drive_app_t *a, uint32_t ms, uint16_t id, const void *data, uint8_t len)
{
    drive_v2_request_t *s = &a->session;
    if (id == V2_ESTOP) {
        a->estop = true;
        inhibit(a,0);
        return;
    }
    // Check before accepting a late COMMIT, including after a missed tick.
    if (a->prepared && expired(a,ms)) inhibit(a,TIMEOUT);
    if (id == V2_PREPARE+a->id && len == sizeof(*s)) {
        drive_v2_request_t q;
        memcpy(&q,data,len);
        if (!q.central_boot || !q.epoch || !q.node_boot || q.node_boot != s->node_boot ||
            !q.request || q.flags || a->permitted || a->id < 1 || a->id > 3) return;
        if (q.central_boot > s->central_boot || (q.central_boot == s->central_boot && q.epoch > s->epoch)) {
            inhibit(a,0);
            *s = q;
            a->prepared_ms = ms;
            a->prepared = true;
            a->estop = false;
            a->errors = 0;
            a->staged.sequence = a->active.sequence = 0;
        }
        if (a->prepared && !memcmp(s,&q,len)) {
            drive_v2_ready_t r = {.session=q,.staged=a->staged.sequence,.applied=a->active.sequence};
            r.session.flags = 1;
            a->io.send(a->io.ctx,V2_READY+a->id,&r,sizeof r);
        }
        return;
    }
    if (!a->prepared || len < 16 || memcmp(s,data,16)) return;
    if (id == V2_PERMISSION+a->id && len == sizeof(*s)) {
        drive_v2_request_t q;
        memcpy(&q,data,len);
        if (q.node_boot != s->node_boot || q.request != s->request) return;
        if (!q.flags) inhibit(a,0);
        else if (q.flags == 1 && !a->permitted && a->committed && ms-a->committed_ms < LEASE) {
            const drive_v2_trajectory_t *t = &a->active;
            if (!t->steer_rate_mdeg_s && !t->steer_accel_mdeg_s2 && !t->wheel_rpm_milli &&
                !t->wheel_accel_rpm_milli_s) a->permitted = true;
        }
    } else if (id == V2_TRAJECTORY+a->id && len == sizeof a->staged) {
        drive_v2_trajectory_t t;
        memcpy(&t,data,len);
        if (!newer(t.sequence,a->staged.sequence) || t.duration_us != 5000 || t.reserved ||
            fabsf((float)t.steer_mdeg)>36000000 || fabsf((float)t.steer_rate_mdeg_s)>2000000 ||
            fabsf((float)t.steer_accel_mdeg_s2)>200000000 || fabsf((float)t.wheel_rpm_milli)>1400000 ||
            fabsf((float)t.wheel_accel_rpm_milli_s)>20000000) return;
        a->staged = t;
        a->pending = true;
        a->staged_ms = ms;
    } else if (id == V2_COMMIT && len == sizeof(drive_v2_commit_t)) {
        drive_v2_commit_t c;
        memcpy(&c,data,len);
        if (!newer(c.sequence,a->active.sequence)) return;
        if (!a->pending || c.sequence != a->staged.sequence || ms-a->staged_ms >= 20) {
            inhibit(a,MISSING);
            return;
        }
        a->active = a->staged;
        a->pending = false;
        a->committed = true;
        a->committed_ms = ms;
    }
}

static void control(drive_app_t *a, uint32_t ms, drive_sample_t m)
{
    const drive_v2_trajectory_t *r = &a->active;
    const uint32_t age = ms-a->committed_ms;
    const float t = age < 5 ? age*.001f : .005f;
    const float steer = (r->steer_mdeg+t*(r->steer_rate_mdeg_s+.5f*t*r->steer_accel_mdeg_s2))*.001f;
    const float wheel = (r->wheel_rpm_milli+t*r->wheel_accel_rpm_milli_s)*.001f;
    // First permitted interval must still be a measured, stationary hold.
    if (!a->controller.profiled && (fabsf(steer-m.steer_deg)>.5f || wheel!=0 ||
        fabsf((float)m.rpm1)>19 || fabsf((float)m.rpm2)>19)) {
        inhibit(a,1);
        return;
    }
    if (!m.amt_ok || !m.motors_ok || !m.calibrated || !isfinite(m.steer_deg) ||
        fabsf(steer-m.steer_deg)>120 || fabsf(wheel)>1406 ||
        fabsf((float)m.rpm1)>=10000 || fabsf((float)m.rpm2)>=10000) {
        inhibit(a,1);
        return;
    }
    unit_controller_t *u = &a->controller;
    const float blend = fabsf(wheel) < 30.f ? fabsf(wheel) / 30.f : 1.f;
    u->config.drive_mode_kp = 90.f - 30.f * blend;
    u->config.drive_mode_ki = 100.f - 50.f * blend;
    unit_measurement_t measured = {m.steer_deg,m.rpm1/19.f,m.rpm2/19.f};
    unit_controller_set_target(u,wheel,steer);
    unit_controller_set_steer_rate_ff_rpm(u,age<5 ? (r->steer_rate_mdeg_s+t*r->steer_accel_mdeg_s2)/6000 : 0);
    unit_controller_set_steer_accel_ff_rpm_per_s(u,age<5 ? r->steer_accel_mdeg_s2/6000.f : 0);
    u->profiled = 1;
    // drive_rc dev16 gain in current units per motor-mode rpm/s.
    u->drive_accel_ff_current = age<5 ? a->drive_accel_ff_gain*r->wheel_accel_rpm_milli_s*.001f/DSD_DRIVE_DRIVE_RATIO : 0;
    unit_controller_update(u,&measured,.001f,&a->output);
}

void drive_tick(drive_app_t *a, uint32_t ms, drive_sample_t m)
{
    bool timeout = a->prepared && expired(a,ms);
    for (unsigned i=0;i<2;i++)
        if (can_fault_step(&a->policy[i],&can_fault_defaults,ms,m.bus[i].tec,m.bus[i].passive,
                           m.bus[i].off,timeout)) inhibit(a,timeout ? TIMEOUT : BUS);
    if (a->permitted && ms-a->last_ms>5) inhibit(a,TIMEOUT);
    a->last_ms = ms;
    if (a->permitted) control(a,ms,m);
    if ((a->permitted || m.motors_ok) && !a->io.current(a->io.ctx,a->output.motor1_current,a->output.motor2_current))
        inhibit(a,BUS);
    if (ms%5) return;
    bool motors = m.motors_ok;
    bool amt = m.amt_ok && isfinite(m.steer_deg) && fabsf(m.steer_deg)<2100000;
    drive_v2_state_t state = {
        .central_boot=a->session.central_boot,.epoch=a->session.epoch,.node_boot=a->session.node_boot,
        .sequence=++a->samples,.time_us=ms*1000,.applied_sequence=a->active.sequence,
        .steer_mdeg=amt ? lroundf(m.steer_deg*1000) : INT32_MIN,
        .steer_rate_mdeg_s=motors ? lroundf((m.rpm1+m.rpm2)*3000.f/19*DSD_DRIVE_STEER_RATIO) : INT32_MIN,
        .wheel_rpm_milli=motors ? lroundf((m.rpm1-m.rpm2)*500.f/19*DSD_DRIVE_DRIVE_RATIO) : INT32_MIN,
        .motor1_rpm_milli=motors ? m.rpm1*1000 : INT32_MIN,.motor2_rpm_milli=motors ? m.rpm2*1000 : INT32_MIN,
        .flags=(amt?V2_AMT:0)|(m.calibrated?V2_CAL:0)|(motors?V2_MOTORS:0)|(a->permitted?V2_OUTPUT:0)|
            (a->estop?V2_STOPPED:0)|((a->errors&MISSING)?V2_MISSING:0)|
            (a->committed && ms-a->committed_ms<LEASE?V2_FRESH:0),
        .validity=(amt?1:0)|(motors?30:0)|(a->committed?32:0),.errors=a->errors
    };
    uint8_t data[64];
    drive_v2_encode_state(&state,data);
    a->io.send(a->io.ctx,V2_STATE+a->id,data,sizeof data);
}
