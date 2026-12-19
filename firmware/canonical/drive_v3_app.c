#include "drive_v3_app.h"
#include "config/unit_control_defaults.h"
#include "generated/robot_constants.h"
#include <math.h>
#include <string.h>

enum { LEASE = DSD_SAFETY_LIMITS_COMMIT_LEASE_MS, TIMEOUT = 1<<10, BUS = 1<<11 };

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
    unit_controller_init(&a->controller, &cfg);
    unit_controller_set_uniform_steer_brake_kp_schedule(&a->controller);
    for (unsigned i = 1; i < UNIT_STEER_GAIN_KNOT_COUNT; ++i)
        a->controller.steer_gain_knots[i].mode_kp *= 1.4f;
}

static void inhibit(drive_app_t *a, uint32_t reason)
{
    if (a->permitted) a->io.current(a->io.ctx,0,0);
    if (reason==TIMEOUT) ++a->timeouts;
    a->braking=a->rejoin=a->local_stop=false;
    a->errors |= reason;
    a->prepared = a->permitted = a->pending = a->committed = false;
    memset(a->history,0,sizeof a->history);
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
    if (!a->permitted) return ms-a->prepared_ms >= 2000;
    const uint32_t age=ms-a->committed_ms;
    // Irrevocable stop at the deadline. Keep braking under feedback until
    // zero or the independent maximum braking window, even if CAN returns.
    if (loss_stage(LOSS_COMMIT,age)==LINK_STOP) a->local_stop=true;
    return a->local_stop && (!a->controller.target.target_wheel_rpm || age>=650);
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
            a->commit_seen = a->staged.sequence = a->active.sequence = 0;
        }
        if (a->prepared && !memcmp(s,&q,len)) {
            drive_v2_ready_t r = {.session=q,.staged=a->staged.sequence,.applied=a->active.sequence};
            r.session.flags = 1;
            a->io.send(a->io.ctx,V2_READY+a->id,&r,sizeof r);
        }
        return;
    }
    if (id!=V2_PERMISSION+a->id && id!=V2_TRAJECTORY+a->id && id!=V2_COMMIT) return;
    if (!a->prepared || len < 16 || memcmp(s,data,16)) { ++a->rejected; return; }
    if (id == V2_PERMISSION+a->id && len == sizeof(*s)) {
        drive_v2_request_t q;
        memcpy(&q,data,len);
        if (q.node_boot != s->node_boot || q.request != s->request) { ++a->rejected; return; }
        if (!q.flags) inhibit(a,0);
        else if (q.flags == 1 && !a->permitted && !a->c620_recovering && a->committed && ms-a->committed_ms < LEASE) {
            const drive_v2_trajectory_t *t = &a->active;
            if (!t->steer_rate_mdeg_s && !t->steer_accel_mdeg_s2 && !t->wheel_rpm_milli &&
                !t->wheel_accel_rpm_milli_s) {
                a->current.good_ms=ms;
                a->permitted = true;
            }
        }
    } else if (id == V2_TRAJECTORY+a->id && len == sizeof a->staged) {
        drive_v2_trajectory_t t;
        memcpy(&t,data,len);
        if (a->local_stop || !newer(t.sequence,a->commit_seen) || !newer(t.sequence,a->staged.sequence) || t.duration_us != 5000 || t.reserved ||
            fabsf((float)t.steer_mdeg)>36000000 || fabsf((float)t.steer_rate_mdeg_s)>2000000 ||
            fabsf((float)t.steer_accel_mdeg_s2)>200000000 || fabsf((float)t.wheel_rpm_milli)>1400000 ||
            fabsf((float)t.wheel_accel_rpm_milli_s)>20000000) { ++a->rejected; return; }
        a->staged = t;
        a->pending = true;
        a->staged_ms = ms;
    } else if (id == V2_COMMIT && len == sizeof(drive_v2_commit_t)) {
        drive_v2_commit_t c;
        memcpy(&c,data,len);
        if (a->local_stop || !newer(c.sequence,a->commit_seen)) { ++a->rejected; return; }
        // Consume even an unmatched sequence. A late pair cannot resurrect it.
        a->missing+=c.sequence-a->commit_seen-1;
        a->commit_seen=c.sequence;
        const uint32_t age=ms-a->committed_ms;
        // Compare deltas, not unsynchronised clock origins. One frame of
        // slack covers local clock granularity and CAN arbitration.
        const int32_t skew=(int32_t)(age*1000u-(c.time_us-a->source_us));
        if (!a->pending || c.sequence != a->staged.sequence || ms-a->staged_ms >= 5 ||
            (a->committed && (skew>=5000 || skew<=-5000))) {
            ++a->missing;
            return;
        }
        if (a->permitted && (c.sequence-a->active.sequence!=1 || age>=8)) a->rejoin=true;
        a->source_us=c.time_us;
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
    float steer = (r->steer_mdeg+t*(r->steer_rate_mdeg_s+.5f*t*r->steer_accel_mdeg_s2))*.001f;
    float wheel = (r->wheel_rpm_milli+t*r->wheel_accel_rpm_milli_s)*.001f;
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
    // Check the actual incoming reference above, before any recovery slew.
    bool ff=age<5;
    if (a->braking) {
        steer=a->steer_target;
        const float prev=u->target.target_wheel_rpm;
        const float decel=.004f*60/(6.2831853f*DSD_DRIVE_WHEEL_RADIUS_M);
        wheel=copysignf(fmaxf(0,fabsf(prev)-decel),prev);
        ff=false;
        a->rejoin=true;
    } else if (a->rejoin) {
        float ds=steer-a->steer_target, dw=wheel-u->target.target_wheel_rpm;
        steer=a->steer_target+fminf(.54f,fmaxf(-.54f,ds));
        wheel=u->target.target_wheel_rpm+fminf(2.f,fmaxf(-2.f,dw));
        a->rejoin=fabsf(ds)>.54f || fabsf(dw)>2.f;
        ff &= !a->rejoin;
    }
    // Bound every 5 ms window, including the last interpolation step of
    // one packet followed by the first recovery step of the next packet.
    const unsigned slot=ms%5;
    if (a->history[slot].ms+5==ms && a->history[slot].ms && !a->braking) {
        const float ds=steer-a->history[slot].steer;
        const float dw=wheel-a->history[slot].wheel;
        if (fabsf(ds)>2.7f) { steer=a->history[slot].steer+copysignf(2.7f,ds); ff=false; }
        if (fabsf(dw)>10.f && wheel!=0) {
            wheel=a->history[slot].wheel+copysignf(10.f,dw);
            ff=false;
        }
    }
    // Check the applied reference too (held or slew-limited during an outage).
    if (fabsf(steer-m.steer_deg)>120) {
        inhibit(a,1);
        return;
    }
    a->history[slot].ms=ms;
    a->history[slot].steer=steer;
    a->history[slot].wheel=wheel;
    const float blend = fabsf(wheel) < 30.f ? fabsf(wheel) / 30.f : 1.f;
    u->config.drive_mode_kp = 90.f - 30.f * blend;
    u->config.drive_mode_ki = 100.f - 50.f * blend;
    unit_measurement_t measured = {m.steer_deg,m.rpm1/19.f,m.rpm2/19.f};
    a->steer_target=steer;
    unit_controller_set_target(u,wheel,steer);
    unit_controller_set_steer_rate_ff_rpm(u,ff ? (r->steer_rate_mdeg_s+t*r->steer_accel_mdeg_s2)/6000 : 0);
    unit_controller_set_steer_accel_ff_rpm_per_s(u,ff ? r->steer_accel_mdeg_s2/6000.f : 0);
    u->profiled = 1;
    // drive_rc dev16 gain in current units per motor-mode rpm/s.
    u->drive_accel_ff_current = ff ? a->drive_accel_ff_gain*r->wheel_accel_rpm_milli_s*.001f/DSD_DRIVE_DRIVE_RATIO : 0;
    unit_controller_update(u,&measured,.001f,&a->output);
}

void drive_tick(drive_app_t *a, uint32_t ms, drive_sample_t m)
{
    const uint32_t elapsed=ms-a->last_ms;
    if (elapsed>=5 && a->last_ms) ++a->late_ticks;
    bool timeout = a->prepared && expired(a,ms);
    bool measured=m.amt_ok && isfinite(m.steer_deg);
    const float predicted=a->angle+(m.rpm1+m.rpm2)*(.003f/19*DSD_DRIVE_STEER_RATIO)*elapsed;
    if (measured && a->permitted && a->angle_known && a->last_ms!=a->amt.good_ms &&
        fabsf(predicted-m.steer_deg)>2.f) measured=m.amt_ok=false;
    loss_stage_t encoder=loss_sample(&a->amt,LOSS_AMT22,ms,measured);
    if (measured) { a->angle=m.steer_deg; a->angle_known=true; }
    else if (a->angle_known && encoder!=LINK_STOP && m.motors_ok) {
        a->angle=m.steer_deg=predicted;
        m.amt_ok=true;
    } else if (encoder==LINK_STOP || a->permitted) a->angle_known=false;
    const loss_stage_t tick=loss_stage(LOSS_DRIVE_TICK,elapsed);
    const loss_stage_t tx=loss_stage(LOSS_C620_TX,ms-a->current.good_ms);
    if (a->permitted) {
        timeout |= tick==LINK_STOP || tx==LINK_STOP;
        a->braking=encoder || tx || tick || a->motor_stale || loss_stage(LOSS_COMMIT,ms-a->committed_ms);
    }
    // After contactor release, an unacknowledged zero can leave TEC high.
    // Only enter recovery with no output permission and no rotor feedback.
    // PREPARE can then power the receivers, but not enable motor current.
    const bool high=m.bus[1].passive || m.bus[1].tec>=can_fault_defaults.tec_fault_threshold;
    if (!high || m.bus[1].off || a->permitted) a->c620_recovering=false;
    else if (!m.motors_ok && !a->c620_recovering) {
        a->c620_recovering=true;
        ++a->c620_recoveries;
    }
    bool healthy=true;
    for (unsigned i=0;i<2;i++) {
        bool fault=can_fault_step(&a->policy[i],&can_fault_defaults,ms,m.bus[i].tec,
                                  m.bus[i].passive,m.bus[i].off,false);
        if (fault && !(i==1 && a->c620_recovering)) healthy=false;
    }
    if (!healthy || timeout) inhibit(a,!healthy ? BUS : TIMEOUT);
    // Drop stale link history only in idle. Never restore a session here.
    if (!timeout && healthy && drive_update_idle(a) && measured && m.calibrated && !m.motors_ok)
        a->errors &= ~(TIMEOUT | BUS);
    a->last_ms = ms;
    if (a->permitted) control(a,ms,m);
    // inhibit() sends the final zero immediately. Don't keep transmitting
    // on cached feedback for the whole 20 ms receive grace period.
    const bool fresh=m.motors_ok && ms-a->motor[0].good_ms<2 && ms-a->motor[1].good_ms<2;
    if (a->permitted || (fresh && !m.bus[1].off)) {
        bool sent=a->io.current(a->io.ctx,a->output.motor1_current,a->output.motor2_current);
        loss_sample(&a->current,LOSS_C620_TX,ms,sent);
    }
    // During power-up there may be no rotor data yet. Skip the incomplete
    // report until the next measurement, without claiming a valid angle.
    if (ms%5 || (!measured && !m.motors_ok && a->angle_known && !a->permitted)) return;
    // Keep real feedback visible to maintenance while idle. In PREPARE
    // withhold motor readiness until zero transmissions restore the link.
    bool motors = m.motors_ok && !(a->prepared && a->c620_recovering);
    bool amt = m.amt_ok && isfinite(m.steer_deg) && fabsf(m.steer_deg)<2100000;
    drive_v2_state_t state = {
        .central_boot=a->session.central_boot,.epoch=a->session.epoch,.node_boot=a->session.node_boot,
        .sequence=++a->samples,.time_us=ms*1000,.applied_sequence=a->active.sequence,
        .steer_mdeg=amt ? lroundf(m.steer_deg*1000) : INT32_MIN,
        .steer_rate_mdeg_s=motors ? lroundf((m.rpm1+m.rpm2)*3000.f/19*DSD_DRIVE_STEER_RATIO) : INT32_MIN,
        .wheel_rpm_milli=motors ? lroundf((m.rpm1-m.rpm2)*500.f/19*DSD_DRIVE_DRIVE_RATIO) : INT32_MIN,
        .motor1_rpm_milli=motors ? m.rpm1*1000 : INT32_MIN,.motor2_rpm_milli=motors ? m.rpm2*1000 : INT32_MIN,
        .flags=(amt?V2_AMT:0)|(m.calibrated?V2_CAL:0)|(motors?V2_MOTORS:0)|(a->permitted?V2_OUTPUT:0)|
            (a->estop?V2_STOPPED:0)|(a->braking?V2_MISSING:0)|
            (a->committed && ms-a->committed_ms<LEASE?V2_FRESH:0),
        .validity=(amt?1:0)|(motors?30:0)|(a->committed?32:0),.errors=a->errors
    };
    uint8_t data[64];
    drive_v2_encode_state(&state,data);
    a->io.send(a->io.ctx,V2_STATE+a->id,data,sizeof data);
}
