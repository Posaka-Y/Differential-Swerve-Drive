#include "control/central_rt_core.h"
#include <math.h>

namespace dsd { namespace central {
using namespace host;
namespace {
constexpr float dt = .005f, max_dv = 4*dt, max_dw = 8*dt;
constexpr uint64_t horizon = DSD_SAFETY_LIMITS_CHUNK_HORIZON_MS_1*1000;
float limit(float value, float bound) { return fmaxf(-bound, fminf(bound, value)); }
float scale(float length, float bound) { return length > bound ? bound/length : 1; }

void slew(float &x, float &y, float tx, float ty, float bound)
{
    const float k=scale(hypotf(tx-x,ty-y),bound);
    x+=k*(tx-x);
    y+=k*(ty-y);
}

bool valid(const Segment &s)
{
    // Reject non-finite values and prevent overflow of the IK products.
    const float fields[] = {s.x,s.vx,s.ax,s.jx,s.y,s.vy,s.ay,s.jy,s.yaw,s.omega,s.alpha};
    for (float f : fields) if (!(fabsf(f) < 1e8f)) return false;
    return s.duration_us != 0;
}

} // namespace

Twist2d trajectory_correction(const CentralFbConfig &fb, const TrajectoryRef &r, const RtInputs &in)
{
    const auto &target = r.pose;
    const auto &measured = in.pose;
    const float c = cosf(measured.yaw), s = sinf(measured.yaw);
    const float x = target.x-measured.x, y = target.y-measured.y;
    const float kd = fb.kp_xy ? fb.kd_xy : 0.f;
    const float vx = fb.kp_xy*(c*x+s*y) + kd*(r.twist.vx_mps-in.twist.vx_mps);
    const float vy = fb.kp_xy*(c*y-s*x) + kd*(r.twist.vy_mps-in.twist.vy_mps);
    const float k = scale(hypotf(vx,vy), fb.max_corr_v_mps);
    const float angle = target.yaw-measured.yaw;
    const float omega = fb.kp_yaw ? fb.kp_yaw*atan2f(sinf(angle),cosf(angle))
        + fb.kd_yaw*(r.twist.omega_rad_per_s-in.twist.omega_rad_per_s) : 0.f;
    return {k*vx, k*vy, limit(omega, fb.max_corr_omega_rad_s)};
}

namespace {
Twist2d add(Twist2d a, Twist2d b)
{
    return {a.vx_mps+b.vx_mps, a.vy_mps+b.vy_mps, a.omega_rad_per_s+b.omega_rad_per_s};
}
}

Pose2d pose_at_tick(const RtInputs &in, uint64_t sample_us, uint64_t now_us)
{
    if (!sample_us || sample_us >= now_us || now_us-sample_us > 10500 || in.degraded_flags)
        return in.pose;
    const float age = (now_us-sample_us)*1e-6f;
    const float turn = age*in.twist.omega_rad_per_s;
    const float mid = in.pose.yaw+.5f*turn;
    const float c = cosf(mid), s = sinf(mid);
    return {in.pose.x+age*(c*in.twist.vx_mps-s*in.twist.vy_mps),
            in.pose.y+age*(s*in.twist.vx_mps+c*in.twist.vy_mps), in.pose.yaw+turn};
}

bool TrajectoryChunkQueue::push(const TrajectoryChunk &chunk, uint64_t now)
{
    if (chunk.chunk_seq <= latest_ || !chunk.segment_count || chunk.segment_count > 3 ||
        chunk.t0_us < now || chunk.t0_us-now > horizon) return false;
    uint64_t span = 0;
    for (unsigned i = 0; i < chunk.segment_count; ++i) {
        if (!valid(chunk.segments[i])) return false;
        span += chunk.segments[i].duration_us;
    }
    if (span > horizon || chunk.t0_us > UINT64_MAX-span) return false;
    unsigned skip = 0, keep = 0;
    while (skip < count_ && entries_[index(skip)].end <= now) ++skip;
    while (skip+keep < count_ && entries_[index(skip+keep)].start < chunk.t0_us) ++keep;
    if (keep+chunk.segment_count > capacity) return false;

    head_ = index(skip);
    count_ = keep;
    latest_ = chunk.chunk_seq;
    uint64_t t = chunk.t0_us;
    if (keep && entries_[index(keep-1)].end > t) entries_[index(keep-1)].end = t;
    for (unsigned i = 0; i < chunk.segment_count; ++i) {
        const auto &s = chunk.segments[i];
        entries_[index(count_++)] = {t, t+s.duration_us, s, latest_};
        t += s.duration_us;
    }
    return true;
}

bool TrajectoryChunkQueue::evaluate(uint64_t now, TrajectoryRef &ref) const
{
    for (unsigned i = 0; i < count_; ++i) {
        const auto &e = entries_[index(i)];
        if (now < e.start || now >= e.end) continue;
        const auto &p = e.segment;
        const float t = (now-e.start)*1e-6f;
        ref.pose = {p.x+t*(p.vx+t*(p.ax/2+t*p.jx/6)), p.y+t*(p.vy+t*(p.ay/2+t*p.jy/6)),
                    p.yaw+t*(p.omega+t*p.alpha/2)};
        const float c = cosf(ref.pose.yaw), s = sinf(ref.pose.yaw);
        const float vx = p.vx+t*(p.ax+t*p.jx/2), vy = p.vy+t*(p.ay+t*p.jy/2);
        const float ax = p.ax+t*p.jx, ay = p.ay+t*p.jy, w = p.omega+t*p.alpha;
        ref.twist = {c*vx+s*vy, c*vy-s*vx, w};
        ref.derivative = {c*ax+s*ay+w*ref.twist.vy_mps, c*ay-s*ax-w*ref.twist.vx_mps, p.alpha};
        ref.chunk_seq = e.seq;
        return true;
    }
    return false;
}

// Check every seam, including a gap or rotation wholly inside the lookahead.
// A soft map update moves the pivot by <=2 mm and turns by <=2 mrad.
bool TrajectoryChunkQueue::continuous_translation(uint64_t from, uint64_t to) const
{
    uint64_t cursor=from;
    for (unsigned i=0; i<count_; ++i) {
        const auto &e=entries_[index(i)];
        if (e.end<=cursor) continue;
        const auto &p=e.segment;
        if (e.start>cursor || p.omega || p.alpha) return false;
        const float t=(e.end-e.start)*1e-6f;
        if (hypotf(p.ax,p.ay)>3.f || hypotf(p.ax+t*p.jx,p.ay+t*p.jy)>3.f) return false;
        if (cursor!=from) {
            TrajectoryRef prev{};
            if (!evaluate(cursor-1,prev) || fabsf(p.yaw-prev.pose.yaw)>.0021f ||
                hypotf(p.x-prev.pose.x,p.y-prev.pose.y)>.0025f) return false;
            const float c=cosf(p.yaw), s=sinf(p.yaw);
            if (hypotf(p.vx,p.vy)<.001f ||
                hypotf(c*p.ax+s*p.ay-prev.derivative.ax_mps2,
                       c*p.ay-s*p.ax-prev.derivative.ay_mps2)>.1f ||
                hypotf(c*p.vx+s*p.vy-prev.twist.vx_mps,
                       c*p.vy-s*p.vx-prev.twist.vy_mps)>.005f) return false;
        }
        if (e.end>to) return true;
        cursor=e.end;
    }
    return false;
}

CentralRtCore::CentralRtCore(uint64_t boot, CentralFbConfig fb) : controller_(boot), fb_(fb) {}

bool CentralRtCore::bind_source(uint64_t boot, uint64_t token)
{
    if (!controller_.bind_source(boot, token)) return false;
    source_ = boot;
    token_ = token;
    input_ = {};
    led_ = {};
    out_.upper = {};
    have_upper_ = upper_mode_ = r1_released_ = false;
    pending_ = mode_ = action_ = request_ = 0;
    stationary_hold_ = false;
    queue_.clear();
    return true;
}

bool CentralRtCore::ingest(const Packet &p, uint64_t rx, uint64_t tx, Frame &reply)
{
    reply.size = 0;
    if (p.header.type == TIME_SYNC) {
        TimeSyncReq req;
        if (!p.read(req) || tx < rx) return false;
        const TimeSyncResp resp{req.host_tx_ns, rx, tx};
        return encode(TIME_SYNC, p.header.seq, &resp, sizeof(resp), reply);
    }
    if (!token_) return false;
    switch (p.header.type) {
    case LED_THEME: {
        // Independent of motion input, mode requests and their watchdogs.
        LedTheme request;
        if (p.header.flags || !p.read(request) || request.seq <= led_.seq || request.theme > 1)
            return false;
        led_ = request;
        led_rx_ = rx;
        return true;
    }
    case TELEOP_INPUT: {
        TeleopInput sample;
        if (!p.read(sample) || sample.sample_seq <= input_.sample_seq ||
            !(fabsf(sample.vx)<1e8f && fabsf(sample.vy)<1e8f && fabsf(sample.omega)<1e8f)) return false;
        // Latch an R1 release: several samples may arrive within one 5 ms control step and the
        // controller must still see it (re-hold requires neutral sticks again).
        if ((input_.flags & R1) && !(sample.flags & R1)) r1_released_ = true;
        input_ = sample;
        received_ = rx;
        if ((sample.flags & Circle) || !(sample.flags & Connected)) action_ = STOP;
        return true;
    }
    case MODE_REQ: {
        ModeReq req;
        if (!p.read(req) || req.req_id <= request_ || req.action < ARM || req.action > RUN_PROBE)
            return false;
        request_ = req.req_id;
        if (action_ && req.action != STOP) {
            if (action_ != CLEAR_FAULT || pending_ || req.action == CLEAR_FAULT) return false;
            pending_ = req.action;
            return true;
        }
        action_ = req.action;
        return true;
    }
    case UPPER_GOAL: {
        UpperGoal g;
        const uint16_t delta = p.header.seq-upper_seq_;
        if (have_upper_ && (!delta || delta >= 0x8000)) return false;
        if (!p.read(g) || !isfinite(g.z_mm) || !isfinite(g.r_mm) || !isfinite(g.theta_deg) ||
            g.gripper_cmd > CAN1_GRIP_OPEN || g.homing_req > 1 ||
            !out_.op.output_permitted || out_.op.state == OperationState::Stopping) return false;
        auto tenths = [](float x) { return can1_sat16(lroundf(10*limit(x,3277))); };
        goal_ = {tenths(g.z_mm),tenths(g.r_mm),tenths(g.theta_deg),g.gripper_cmd,
                 uint8_t(CAN1_ENABLE | (g.homing_req ? CAN1_HOME : 0))};
        upper_rx_ = rx;
        have_upper_ = true;
        upper_seq_ = p.header.seq;
        return true;
    }
    case TRAJECTORY_CHUNK: {
        TrajectoryChunk chunk{};
        if (p.header.length < offsetof(TrajectoryChunk, segments) || p.header.length > sizeof(chunk))
            return false;
        memcpy(&chunk, p.data, p.header.length);
        return (out_.op.state == OperationState::Ready || out_.op.state == OperationState::Running)
            && chunk.epoch == out_.op.epoch && chunk.size() == p.header.length && queue_.push(chunk,rx);
    }
    default: return false;
    }
}

bool CentralRtCore::emit_upper_state(uint16_t seq, uint64_t time, const can1_upper_state_t &s,
                                     Frame &frame) const
{
    const UpperState state{time,s.z_01mm*.1f,s.r_01mm*.1f,s.theta_01deg*.1f,
                           uint8_t(s.limits_gripper & 15),uint8_t(s.limits_gripper >> 4),s.state_guard};
    return encode(UPPER_STATE,seq,&state,sizeof(state),frame);
}

namespace {
// Same thresholds as the teleop stationary check and the drive MOTION_SETTLED band.
constexpr float kUpperStillMps = 0.01f, kUpperStillRadPerS = 0.02f, kUpperStillRpm = 12.0f;
constexpr uint64_t kUpperSettleUs = 100000;  // continuous stop before upper mode, as stop_confirmed
constexpr uint8_t kUpperReady = 2;          // upper_canonical_core.h UPPER_READY (low 7 bits)
}

// Outside upper mode a homed upper body holds its measured pose, so a short loss of the
// stationary condition neither drops the origin nor lets Z sag. Unhomed (or homing): disabled.
can1_upper_goal_t CentralRtCore::upper_hold(const UpperFeedback &u) const
{
    if (!u.valid || (u.state_guard & 0x7F) != kUpperReady) return {};
    return {u.z_01mm, u.r_01mm, u.theta_01deg, CAN1_GRIP_HOLD, CAN1_ENABLE};
}

void CentralRtCore::decelerate()
{
    // A single body ramp scales the last allocation, preserving all steer targets.
    auto &v = out_.command;
    const float ticks = fmaxf(hypotf(v.vx_mps,v.vy_mps)/max_dv, fabsf(v.omega_rad_per_s)/max_dw);
    const float k = ticks > 1 ? 1-1/ticks : 0;
    out_.derivative = {(k-1)*v.vx_mps/dt, (k-1)*v.vy_mps/dt, (k-1)*v.omega_rad_per_s/dt};
    v = {k*v.vx_mps, k*v.vy_mps, k*v.omega_rad_per_s};
    for (auto &m : out_.allocation.modules) {
        m.steer_rate_deg_per_s = 0;
        m.wheel_accel_rpm_per_s = (k-1)*m.wheel_rpm/dt;
        m.wheel_rpm *= k;
        m.held_at_zero_speed = k == 0;
    }
}

const RtOutput &CentralRtCore::step(uint64_t now, RtInputs in)
{
    auto &s = in.safety;
    for (const auto &wheel : in.wheels)
        if (!wheel.valid || !isfinite(wheel.steer_unwrapped_deg) || !isfinite(wheel.wheel_rpm))
            s.drives_ok = false;
    if ((in.degraded_flags & ESTIMATOR_FATAL) || !isfinite(in.pose.x) || !isfinite(in.pose.y) || !isfinite(in.pose.yaw)) s.odometry_ok = false;
    auto &a = s.input;
    a.source_boot = source_;
    a.connection_token = token_;
    a.sequence = input_.sample_seq;
    const uint64_t age = (now > received_ ? (now - received_) / 1000 : 0) + input_.age_ms;
    a.age_ms = age > UINT32_MAX ? UINT32_MAX : uint32_t(age);
    a.connected = input_.flags & Connected;
    a.options = input_.flags & Options;
    a.circle = input_.flags & Circle;
    a.r1 = input_.flags & R1;
    a.axes_neutral = (input_.flags & Neutral) && !input_.vx && !input_.vy && !input_.omega;
    // Drive and upper motion are exclusive: no R1 until the hold frame is confirmed sent.
    if (upper_mode_ || in.upper_hold_ack != hold_seq_ || r1_released_) a.r1 = false;
    r1_released_ = false;
    s.options_start = in.local_manual;
    s.arm_requested = action_ == ARM;
    s.clear_fault = action_ == CLEAR_FAULT;
    s.stop_requested = s.stop_requested || action_ == STOP;
    const auto previous = out_.op.state;
    out_.reference = {};
    const bool active = queue_.evaluate(now, out_.reference);
    if (previous == OperationState::Ready && a.axes_neutral) {
        // Only the bounded ground probe may yield to a primed trajectory.
        // Manual RC remains exclusive for the entire powered epoch.
        if (!mode_ && (action_ == RUN_TELEOP || action_ == RUN_PROBE)) mode_ = action_;
        if ((!mode_ || mode_ == RUN_PROBE) && action_ == RUN_TRAJ && active && a.r1)
            mode_ = RUN_TRAJ;
    }
    if (mode_ == RUN_PROBE && (input_.vx || input_.vy || fabsf(input_.omega) > .55f))
        s.stop_requested = true;
    action_ = s.stop_requested || !s.odometry_ok ? 0 : pending_;
    pending_ = 0;
    s.teleop_enabled = in.local_manual || mode_ == RUN_TELEOP || mode_ == RUN_PROBE;
    s.trajectory_enabled = mode_ == RUN_TRAJ;
    if (s.trajectory_enabled && (!active || !a.r1 || !a.axes_neutral)) s.stop_requested = true;
    out_.op = controller_.step(now/1000, s);
    const auto &op = out_.op;
    // Never move the chassis and the upper body together. Upper mode starts only in Ready with
    // a zero drive command and measured wheels plus odometry still for 100 ms; it ends on any
    // motion, goal timeout or state change, after which drive waits for the hold-frame ack.
    const auto &cmd = out_.command;  // previous tick's drive command
    bool still = op.output_permitted && op.state == OperationState::Ready && !a.r1 &&
                 !cmd.vx_mps && !cmd.vy_mps && !cmd.omega_rad_per_s &&
                 hypotf(in.twist.vx_mps,in.twist.vy_mps) < kUpperStillMps &&
                 fabsf(in.twist.omega_rad_per_s) < kUpperStillRadPerS;
    for (const auto &wheel : in.wheels) still = still && fabsf(wheel.wheel_rpm) <= kUpperStillRpm;
    if (still && !still_) still_since_ = now;
    still_ = still;
    const bool goal_fresh = have_upper_ &&
        !(now > upper_rx_ && now - upper_rx_ >= DSD_SAFETY_LIMITS_TELEOP_TIMEOUT_MS*1000u);
    out_.upper_motion = false;
    if (!op.output_permitted || op.state == OperationState::Stopping) {
        upper_mode_ = false;
        out_.upper = {};
    } else {
        if (upper_mode_ && !(goal_fresh && still)) {
            upper_mode_ = false;
            ++hold_seq_;
        }
        if (!upper_mode_ && goal_fresh && still && now - still_since_ >= kUpperSettleUs &&
            in.upper_hold_ack == hold_seq_) upper_mode_ = true;
        out_.upper_motion = upper_mode_;
        out_.upper = upper_mode_ ? goal_ : upper_hold(in.upper);
    }
    out_.upper_hold_seq = hold_seq_;
    if (!s.estop_ok) out_.upper.flags = CAN1_ESTOP;
    if (!op.output_permitted || op.state == OperationState::Stopping) {
        mode_ = 0;
        queue_.clear();
    }
    if (!op.track_operator || !s.trajectory_enabled || op.start_accepted)
        stationary_hold_ = false;
    if (!op.track_operator || !s.trajectory_enabled) out_.reference = {};
    using_lead_=false;
    if (!op.track_operator || !s.trajectory_enabled || previous!=OperationState::Running) {
        lead_delta_={};
        lead_acc_={};
        fb_delta_={};
    }
    const auto &v = in.twist;
    out_.state = {now, in.pose.x, in.pose.y, in.pose.yaw, v.vx_mps, v.vy_mps, v.omega_rad_per_s,
                  uint8_t(op.state), uint8_t(op.reason), uint8_t(op.motor_power_enable),
                  in.degraded_flags, out_.reference.chunk_seq};
    for (auto &acc : out_.steer_accel_dps2) acc = 0;
    if (!op.output_permitted) {
        ik_ = {};
        out_.command = {};
        out_.derivative = {};
        out_.allocation = {};
        return out_;
    }
    if (!op.track_operator && previous != OperationState::Starting) {
        decelerate();
        return out_;
    }

    TrajectoryRef next{};
    bool preview = false;
    if (s.trajectory_enabled) {
        const auto &r = out_.reference;
        // Keep hold, watchdog and reported applied sequence on the live reference.
        auto corr = trajectory_correction(fb_, r, in);
        const auto live_corr=corr;
        TrajectoryRef future{};
        const bool forecast=preview_us_ && (!lead_us_ || previous==OperationState::Running) &&
            !in.degraded_flags && !r.twist.omega_rad_per_s &&
            hypotf(r.twist.vx_mps,r.twist.vy_mps) >= .001f &&
            queue_.evaluate(now+preview_us_,future) && !future.twist.omega_rad_per_s &&
            (map_feedback_ ? queue_.continuous_translation(now,now+preview_us_) :
                             future.pose.yaw==r.pose.yaw);
        if (forecast) {
            const float h=preview_us_*1e-6f;
            const float c=cosf(in.pose.yaw), s=sinf(in.pose.yaw);
            RtInputs predicted=in;
            predicted.pose.x+=h*(c*v.vx_mps-s*v.vy_mps);
            predicted.pose.y+=h*(s*v.vx_mps+c*v.vy_mps);
            predicted.pose.yaw+=h*v.omega_rad_per_s;
            corr=trajectory_correction(fb_,future,predicted);
        }
        // Taper corrections into a planned stop only once inside the terminal
        // deadband so residual noise never chatters steering, while errors > 10 mm
        // still pull cleanly to the goal.
        const float linear = hypotf(r.twist.vx_mps,r.twist.vy_mps);
        if (map_feedback_ && lead_us_) {
            // Limit only the preview increment, never the live feedback or STOP.
            slew(fb_delta_.vx_mps,fb_delta_.vy_mps,corr.vx_mps-live_corr.vx_mps,
                 corr.vy_mps-live_corr.vy_mps,.004f);
            fb_delta_.omega_rad_per_s+=limit(corr.omega_rad_per_s-live_corr.omega_rad_per_s
                                             -fb_delta_.omega_rad_per_s,.004f);
            if (linear<.001f || r.twist.omega_rad_per_s) fb_delta_={};
            corr=add(live_corr,fb_delta_);
            const float k=scale(hypotf(corr.vx_mps,corr.vy_mps),fb_.max_corr_v_mps);
            corr={k*corr.vx_mps,k*corr.vy_mps,limit(corr.omega_rad_per_s,fb_.max_corr_omega_rad_s)};
        }
        const float speed = linear
                          + kProjectModuleRadiusM*fabsf(r.twist.omega_rad_per_s);
        const float pos_err = hypotf(r.pose.x - in.pose.x, r.pose.y - in.pose.y);
        const float yaw_err = fabsf(atan2f(sinf(r.pose.yaw - in.pose.yaw), cosf(r.pose.yaw - in.pose.yaw)));
        // Once settled, ignore small excursions across the taper boundary.
        constexpr float deg = 0.01745329252f;
        if (linear >= .001f || fabsf(r.twist.omega_rad_per_s) >= .001f ||
            pos_err > .012f || yaw_err > deg) {
            stationary_hold_ = false;
        } else if (pos_err <= .010f && yaw_err <= .5f*deg &&
                   hypotf(v.vx_mps,v.vy_mps) <= .02f && fabsf(v.omega_rad_per_s) <= .05f) {
            stationary_hold_ = true;
        }
        auto smoothstep = [](float u) {
            u = fminf(1.f,fmaxf(0.f,u));
            return u*u*(3-2*u);
        };
        const float end_pull = smoothstep(fmaxf((pos_err-.006f)/.004f,(yaw_err-.009f)/.006f));
        const float gain = stationary_hold_ ? 0.f : fmaxf(end_pull, fminf(1.0f, fb_.feedback_taper_mps > 0 ? speed/fb_.feedback_taper_mps : 0.f));
        corr = {gain*corr.vx_mps, gain*corr.vy_mps, gain*corr.omega_rad_per_s};
        out_.command = add(r.twist, corr);
        out_.derivative = r.derivative;
        preview = queue_.evaluate(now+5000, next);
        next.twist = add(next.twist, corr);
        if (lead_us_) {
            // FF is independent of the feedback horizon. In particular, do not
            // add the two horizons or advance the correction a second time.
            Twist2d delta{};
            TwistDerivative2d acc{};
            const auto &a=r.derivative;
            if (previous==OperationState::Running && !in.degraded_flags && linear>.05f &&
                ((forecast && map_feedback_ && preview_us_==lead_us_) ||
                 (queue_.evaluate(now+lead_us_,future) &&
                  queue_.continuous_translation(now,now+lead_us_)))) {
                const auto &f=future.twist;
                const auto &b=future.derivative;
                const float x=f.vx_mps-r.twist.vx_mps, y=f.vy_mps-r.twist.vy_mps;
                if (hypotf(x,y)<=2.5f*lead_us_*1e-6f && hypotf(b.ax_mps2,b.ay_mps2)<=3.f &&
                    f.vx_mps*r.twist.vx_mps+f.vy_mps*r.twist.vy_mps>0) {
                    const float k=smoothstep((linear-.05f)/.15f);
                    delta={k*x,k*y,0};
                    acc={k*(b.ax_mps2-a.ax_mps2),k*(b.ay_mps2-a.ay_mps2),0};
                    using_lead_=true;
                }
            }
            // Slew the offset back to zero on loss. Never extrapolate a
            // missing packet, carry an offset into hold, or filter STOP.
            slew(lead_delta_.vx_mps,lead_delta_.vy_mps,delta.vx_mps,delta.vy_mps,.008f);
            slew(lead_acc_.ax_mps2,lead_acc_.ay_mps2,acc.ax_mps2,acc.ay_mps2,.2f);
            if (linear<=.001f || r.twist.omega_rad_per_s) {
                lead_delta_={};
                lead_acc_={};
            }
            out_.command=add(out_.command,lead_delta_);
            out_.derivative.ax_mps2+=lead_acc_.ax_mps2;
            out_.derivative.ay_mps2+=lead_acc_.ay_mps2;
            // Use the same offset over the 5 ms Drive interpolation interval.
            next.twist=add(next.twist,lead_delta_);
            next.derivative.ax_mps2+=lead_acc_.ax_mps2;
            next.derivative.ay_mps2+=lead_acc_.ay_mps2;
        }
    } else if (op.track_operator) {
        auto &cmd = out_.command;
        const float x = input_.vx-cmd.vx_mps, y = input_.vy-cmd.vy_mps;
        const float k = scale(hypotf(x,y),max_dv), w = limit(input_.omega-cmd.omega_rad_per_s,max_dw);
        out_.derivative = {k*x/dt, k*y/dt, w/dt};
        cmd = add(cmd, {k*x,k*y,w});
    }
    coordinate_twist(config_, out_.command, out_.derivative, in.wheels, &ik_, &out_.allocation, dt);
    if (preview) {
        CoordinatorState copy = ik_;
        CoordinatorOutput end;
        coordinate_twist(config_, next.twist, next.derivative, in.wheels, &copy, &end, dt);
        for (int i = 0; i < kDriveModuleCount; ++i) {
            const auto &m = out_.allocation.modules[i];
            if (!m.held_at_zero_speed && !end.modules[i].held_at_zero_speed) {
                const float end_rate = end.modules[i].steer_rate_deg_per_s;
                const float rpm = fminf(fabsf(m.wheel_rpm),fabsf(end.modules[i].wheel_rpm));
                const float v = rpm*config_.modules[i].wheel_radius_m*.104719755f;
                // Bound the entire Drive interpolation, including the end rate.
                const float rate = m.steer_rate_deg_per_s;
                const float accel = v*v/(v*v+.04f*.04f)*limit((end_rate-rate)/dt, 3600.f);
                out_.steer_accel_dps2[i] = (limit(rate+dt*accel, kMaxSteerDps)-rate)/dt;
            }
        }
    }
    return out_;
}
} }
