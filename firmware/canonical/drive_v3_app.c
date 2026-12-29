#include "drive_v3_app.h"
#include "config/unit_control_defaults.h"
#include "generated/robot_constants.h"
#include <math.h>
#include <string.h>

enum { LEASE = DSD_SAFETY_LIMITS_COMMIT_LEASE_MS };
static const float rotor_ratio = 3591.0f / 187.0f;

void drive_init(drive_app_t *a, drive_io_t io, uint8_t id, uint64_t boot)
{
    *a = (drive_app_t){.io=io, .id=id, .session.node_boot=boot, .drive_accel_ff_gain=2.0f};
    unit_controller_config_t cfg = unit_controller_bench_defaults;
    /* Match deployed ground drive_rc (cbc11e52) mechanical/braking headroom. */
    cfg.steer_max_rpm = 90.0f;
    cfg.steer_accel_rpm_per_s = 480.0f;
    cfg.mode_integral_limit = 2400.0f;
    cfg.drive_onset_integral_clamp_current = 1200.0f;
    /* Steering tune of the same deployed drive_rc. Its wheel friction FF is not
     * ported: compare that on the ground first (it overshoots with lifted wheels). */
    cfg.angle_kp_rpm_per_deg = 5.5f;
    cfg.moving_angle_kp_rpm_per_deg = 4.9f;
    cfg.steer_mode_kp = 92.0f;
    cfg.steer_brake_kp_multiplier = 1.35f;
    cfg.steer_accel_ff_current_per_mode_rpm_per_s = 1.0f;
    cfg.steer_decel_ff_current_per_mode_rpm_per_s = 1.0f;
    cfg.steer_position_friction_gain = 0.0f; /* printed seam repaired */
    cfg.hold_enter_deg = .35f;
    cfg.hold_exit_deg = .70f;
    cfg.hold_settle_ticks = 180;
    cfg.steer_ff_width_rpm = .25f;
#if defined(DSD_DRIVE_STATIONARY_DEADBAND_CANDIDATE) && DSD_DRIVE_STATIONARY_DEADBAND_CANDIDATE
    /* Opt-in isolated candidate for 2026-12-20 ID1 hold re-rotation countermeasure:
     * covers arrival steer residuals up to 0.50 deg (12/20 worst was 0.469 deg)
     * while stopping angle-P, steer friction FF, and steer/drive I growth at rest. */
    cfg.hold_enter_deg = .50f;
    cfg.hold_exit_deg = .75f;
    cfg.hold_settle_ticks = 180;
    cfg.steer_ff_width_rpm = .25f;
#endif
    cfg.velocity_observer_blend = .5f;
    cfg.dob_gain = .15f;
    cfg.dob_max_current = 600;
    for (unsigned i=0; i<2; ++i) {
        /* Nominal reflected inertia 2e-5 kg m^2, pending identification. */
        a->observer[i].b0 = .0156f / (819.2f * 2e-5f);
        a->observer[i].omega_o = 6.2831853f * 70;
        a->observer[i].tau_q = .015f;
        a->observer[i].dob_max_current = cfg.dob_max_current;
    }
    unit_controller_init(&a->controller, &cfg);
    unit_controller_set_uniform_steer_brake_kp_schedule(&a->controller);
    for (unsigned i = 1; i < UNIT_STEER_GAIN_KNOT_COUNT; ++i)
        a->controller.steer_gain_knots[i].mode_kp *= 1.4f;
}

void drive_apply_stationary_deadband(drive_app_t *a,
                                     const drive_stationary_deadband_config_t *cfg)
{
    if (!a || !cfg) return;
    unit_controller_config_t *u = &a->controller.config;
    if (!cfg->enabled) {
        u->hold_settle_ticks = 0;
        u->hold_enter_deg = 0.0f;
        u->hold_exit_deg = 0.0f;
        u->steer_ff_width_rpm = 0.0f;
        a->controller.holding = 0;
        a->controller.quiet_ticks = 0;
        return;
    }
    const float enter = (isfinite(cfg->enter_deg) && cfg->enter_deg > 0.0f) ? cfg->enter_deg : 0.50f;
    const float min_exit = enter + 0.15f;
    const float exit = (isfinite(cfg->exit_deg) && cfg->exit_deg >= min_exit) ? cfg->exit_deg : min_exit;
    u->hold_enter_deg = enter;
    u->hold_exit_deg = exit;
    u->hold_settle_ticks = cfg->settle_ticks ? cfg->settle_ticks : 180;
    u->steer_ff_width_rpm = (isfinite(cfg->steer_ff_width_rpm) && cfg->steer_ff_width_rpm >= 0.0f)
        ? cfg->steer_ff_width_rpm : 0.25f;
    a->controller.holding = 0;
    a->controller.quiet_ticks = 0;
}

static void inhibit(drive_app_t *a, uint32_t reason)
{
    if (a->permitted) a->io.current(a->io.ctx,0,0);
    a->braking = a->rejoin = a->local_stop = false;
    unit_controller_set_target(&a->controller,0,0);
    a->errors |= reason;
    a->prepared = a->permitted = a->pending = a->committed = false;
    unit_controller_reset(&a->controller);
    for (unsigned i=0; i<2; ++i) rotor_observer_reset(&a->observer[i]);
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
    if (!a->permitted) return ms-a->prepared_ms >= 5000;
    const uint32_t age = ms-a->committed_ms;
    if (age >= LEASE) a->local_stop = true;
    // No rejoin after lease expiry. Bound braking even with a stalled wheel.
    return a->local_stop && (a->controller.target.target_wheel_rpm == 0 || age >= 650);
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
    if (a->prepared && expired(a,ms)) inhibit(a,DRIVE_ERR_TIMEOUT);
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
            a->idle_c620_event = false;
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
        else if (q.flags == 1 && !a->permitted && !a->c620_recovering && a->committed && ms-a->committed_ms < LEASE) {
            const drive_v2_trajectory_t *t = &a->active;
            if (!t->steer_rate_mdeg_s && !t->steer_accel_mdeg_s2 && !t->wheel_rpm_milli &&
                !t->wheel_accel_rpm_milli_s) a->permitted = true;
        }
    } else if (a->local_stop) {
        return;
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
            inhibit(a,DRIVE_ERR_MISSING);
            return;
        }
        a->active = a->staged;
        a->pending = false;
        a->committed = true;
        a->committed_ms = ms;
    }
}

static void control(drive_app_t *a, uint32_t ms, drive_sample_t m, float dt)
{
    const drive_v2_trajectory_t *r = &a->active;
    const uint32_t age = ms-a->committed_ms;
    const float t = age < 5 ? age*.001f : .005f;
    float steer = (r->steer_mdeg+t*(r->steer_rate_mdeg_s+.5f*t*r->steer_accel_mdeg_s2))*.001f;
    float wheel = (r->wheel_rpm_milli+t*r->wheel_accel_rpm_milli_s)*.001f;
    unit_controller_t *u = &a->controller;
    uint32_t errors = 0;
    if (!m.amt_ok || !isfinite(m.steer_deg)) errors |= DRIVE_ERR_AMT;
    if (!m.motors_ok || (!u->profiled && a->motor_stale)) errors |= DRIVE_ERR_MOTORS;
    if (!m.calibrated) errors |= DRIVE_ERR_CAL;
    if (fabsf(steer-m.steer_deg)>120 || fabsf(wheel)>1406 ||
        fabsf((float)m.rpm1)>=10000 || fabsf((float)m.rpm2)>=10000)
        errors |= DRIVE_ERR_LIMITS;
    if (!u->profiled && (fabsf(steer-m.steer_deg)>.5f || wheel!=0 ||
        fabsf((float)m.rpm1)>rotor_ratio || fabsf((float)m.rpm2)>rotor_ratio ||
        r->steer_rate_mdeg_s || r->steer_accel_mdeg_s2 || r->wheel_accel_rpm_milli_s))
        errors |= DRIVE_ERR_INIT_MOTION;
    if (errors) {
        inhibit(a,errors);
        return;
    }
    bool ff = age<5 && !a->braking;
    if (a->braking) {
        steer = u->profiled ? a->steer_target : m.steer_deg;
        const float prev = u->target.target_wheel_rpm;
        const float step = 4.f*dt*60/(6.2831853f*DSD_DRIVE_WHEEL_RADIUS_M);
        wheel = copysignf(fmaxf(0,fabsf(prev)-step),prev);
        a->rejoin = true;
    } else if (a->rejoin) {
        // DEV1 recovery slew. Never step back to cruise after braking.
        const float ds = steer-a->steer_target;
        const float dw = wheel-u->target.target_wheel_rpm;
        const float s = 540.f*dt, w = 2000.f*dt;
        steer = a->steer_target + fminf(s,fmaxf(-s,ds));
        wheel = u->target.target_wheel_rpm + fminf(w,fmaxf(-w,dw));
        a->rejoin = fabsf(ds)>s || fabsf(dw)>w;
        ff = ff && !a->rejoin;
    }
    a->steer_target = steer;
    const float blend = fabsf(wheel) < 30.f ? fabsf(wheel) / 30.f : 1.f;
    // Restore the dev16 low-speed PI only. No friction FF or stuck-Ki boost.
    u->config.drive_mode_kp = 90.f - 30.f * blend;
    u->config.drive_mode_ki = 100.f - 50.f * blend;
    float rpm[2] = {m.rpm1,m.rpm2};
    const int16_t cmd[2] = {a->output.motor1_current,a->output.motor2_current};
    for (unsigned i=0; i<2; ++i) {
        rotor_observer_t *o = &a->observer[i];
        u->dob_current[i] = 0;
        if (!m.rotor_updated[i] || a->motor_stale || m.bus[1].off) {
            rotor_observer_reset(o);
            continue;
        }
        const float estimate = rotor_observer_step(o,m.rotor[i],cmd[i],dt);
        /* Keep original RPM for safety checks, braking and stop settling.
         * Reject ambiguous acquisition or implausible encoder jumps. */
        if (o->samples < 2) continue;
        if (fabsf(estimate-rpm[i]) > 500) {
            rotor_observer_reset(o);
            continue;
        }
        if (wheel == 0 || a->braking || u->holding || u->combined_saturated) {
            o->dist_current = 0;
            continue;
        }
        rpm[i] += u->config.velocity_observer_blend * (estimate-rpm[i]);
        u->dob_current[i] = o->dist_current;
    }
    unit_measurement_t measured = {m.steer_deg,rpm[0]/rotor_ratio,rpm[1]/rotor_ratio};
    unit_controller_set_target(u,wheel,steer);
    unit_controller_set_steer_rate_ff_rpm(u,ff ? (r->steer_rate_mdeg_s+t*r->steer_accel_mdeg_s2)/6000 : 0);
    unit_controller_set_steer_accel_ff_rpm_per_s(u,ff ? r->steer_accel_mdeg_s2/6000.f : 0);
    u->profiled = 1;
    // drive_rc dev16 gain in current units per motor-mode rpm/s.
    u->drive_accel_ff_current = ff ? a->drive_accel_ff_gain*r->wheel_accel_rpm_milli_s*.001f/DSD_DRIVE_DRIVE_RATIO : 0;
    unit_controller_update(u,&measured,dt,&a->output);
}

void drive_tick(drive_app_t *a, uint32_t ms, drive_sample_t m)
{
    bool timeout = a->prepared && expired(a,ms);
    const uint32_t elapsed = ms-a->last_ms;
    const float dt = .001f * (elapsed>5 ? 5 : elapsed ? elapsed : 1);
    const bool measured = m.amt_ok && isfinite(m.steer_deg);
    const uint32_t gap = ms-a->angle_ms;
    const float predicted = a->angle + (m.rpm1+m.rpm2)*(.003f/rotor_ratio*DSD_DRIVE_STEER_RATIO)*elapsed;
    m.amt_ok = measured;
    if (measured) {
        if (a->permitted && a->angle_known && gap>elapsed && fabsf(predicted-m.steer_deg)>2.f)
            m.amt_ok = false;
        a->angle = m.steer_deg;
        a->angle_known = true;
        a->angle_ms = ms;
    } else if (a->permitted && a->controller.profiled && a->angle_known && gap<=2 &&
               m.motors_ok && !a->motor_stale) {
        a->angle = m.steer_deg = predicted;
        m.amt_ok = true;
    } else a->angle_known = false;

    // Classify before any inhibit: a trip during this tick is never an idle event.
    const bool idle = drive_update_idle(a);
    const bool high = m.bus[1].passive || m.bus[1].tec >= can_fault_defaults.tec_fault_threshold;
    if (!high || m.bus[1].off || a->permitted) a->c620_recovering = false;
    else if (idle && !m.motors_ok) a->c620_recovering = true;
    for (unsigned i=0;i<2;i++) {
        if (!can_fault_step(&a->policy[i],&can_fault_defaults,ms,m.bus[i].tec,m.bus[i].passive,
                            m.bus[i].off,timeout)) continue;
        if (i==1 && a->c620_recovering && !timeout && !idle) continue;
        if (idle && i==1 && !m.bus[i].off) a->idle_c620_event = true;
        else inhibit(a,timeout ? DRIVE_ERR_TIMEOUT : DRIVE_ERR_BUS);
    }
    if (a->permitted && ms-a->last_ms>5) inhibit(a,DRIVE_ERR_TIMEOUT);
    a->last_ms = ms;
    if (a->permitted) {
        a->braking = a->local_stop || ms-a->committed_ms >= 30 || a->motor_stale;
        control(a,ms,m,dt);
    }
    const bool refresh = m.motors_ok && !a->motor_stale && !m.bus[1].off;
    if ((a->permitted || refresh) &&
        !a->io.current(a->io.ctx,a->output.motor1_current,a->output.motor2_current)) {
        // A zero-current refresh can lose its recipients when C620 power is cut.
        if (idle) a->idle_c620_event = true;
        else inhibit(a,DRIVE_ERR_BUS);
    }
    /* STATE occupies every fifth tick. Diagnostics are best effort. */
    if (ms%20 == 12) {
        const drive_v2_current_t frame = {
            a->output.motor1_current, a->output.motor2_current,
            m.actual_current[0], m.actual_current[1], m.rotor[0], m.rotor[1], ms*1000u
        };
        (void)a->io.send(a->io.ctx,V2_CURRENT+a->id,&frame,sizeof frame);
    }
    if (ms%5) return;
    bool motors = m.motors_ok && !(a->prepared && a->c620_recovering);
    bool amt = m.amt_ok && isfinite(m.steer_deg) && fabsf(m.steer_deg)<2100000;
    drive_v2_state_t state = {
        .central_boot=a->session.central_boot,.epoch=a->session.epoch,.node_boot=a->session.node_boot,
        .sequence=++a->samples,.time_us=ms*1000,.applied_sequence=a->active.sequence,
        .steer_mdeg=amt ? lroundf(m.steer_deg*1000) : INT32_MIN,
        .steer_rate_mdeg_s=motors ? lroundf((m.rpm1+m.rpm2)*3000.f/rotor_ratio*DSD_DRIVE_STEER_RATIO) : INT32_MIN,
        .wheel_rpm_milli=motors ? lroundf((m.rpm1-m.rpm2)*500.f/rotor_ratio*DSD_DRIVE_DRIVE_RATIO) : INT32_MIN,
        .motor1_rpm_milli=motors ? m.rpm1*1000 : INT32_MIN,.motor2_rpm_milli=motors ? m.rpm2*1000 : INT32_MIN,
        .flags=(amt?V2_AMT:0)|(m.calibrated?V2_CAL:0)|(motors?V2_MOTORS:0)|(a->permitted?V2_OUTPUT:0)|
            (a->estop?V2_STOPPED:0)|((a->braking || (a->errors&DRIVE_ERR_MISSING))?V2_MISSING:0)|
            (a->committed && ms-a->committed_ms<LEASE?V2_FRESH:0),
        .validity=(amt?1:0)|(motors?30:0)|(a->committed?32:0),.errors=a->errors | (a->idle_c620_event ? DRIVE_ERR_BUS : 0)
    };
    uint8_t data[64];
    drive_v2_encode_state(&state,data);
    if (a->io.send(a->io.ctx,V2_STATE+a->id,data,sizeof data)) a->idle_c620_event = false;
}
