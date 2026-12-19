#include "control/central_rt_core.h"
#include <math.h>

namespace dsd { namespace central {
using namespace host;
namespace {
constexpr float dt = .005f, max_dv = 4*dt, max_dw = 8*dt;
constexpr float feedback_taper_mps = .2f;
constexpr uint64_t horizon = DSD_SAFETY_LIMITS_CHUNK_HORIZON_MS_1*1000;
float limit(float value, float bound) { return fmaxf(-bound, fminf(bound, value)); }
float scale(float length, float bound) { return length > bound ? bound/length : 1; }

bool valid(const Segment &s)
{
    // Reject non-finite values and prevent overflow of the IK products.
    const float fields[] = {s.x,s.vx,s.ax,s.jx,s.y,s.vy,s.ay,s.jy,s.yaw,s.omega,s.alpha};
    for (float f : fields) if (!(fabsf(f) < 1e8f)) return false;
    return s.duration_us != 0;
}

Twist2d correction(const CentralFbConfig &fb, Pose2d target, Pose2d measured)
{
    const float c = cosf(measured.yaw), s = sinf(measured.yaw);
    const float x = target.x-measured.x, y = target.y-measured.y;
    const float k = fb.kp_xy * scale(fb.kp_xy*hypotf(x,y), fb.max_corr_v_mps);
    const float angle = target.yaw-measured.yaw;
    return {k*(c*x+s*y), k*(c*y-s*x),
            limit(fb.kp_yaw*atan2f(sinf(angle),cosf(angle)), fb.max_corr_omega_rad_s)};
}

Twist2d add(Twist2d a, Twist2d b)
{
    return {a.vx_mps+b.vx_mps, a.vy_mps+b.vy_mps, a.omega_rad_per_s+b.omega_rad_per_s};
}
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
    mode_ = action_ = request_ = input_seen_ = 0;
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
        if (!p.read(sample) || sample.sample_seq <= input_seen_ ||
            !(fabsf(sample.vx)<1e8f && fabsf(sample.vy)<1e8f && fabsf(sample.omega)<1e8f)) {
            ++rejected_inputs_;
            return false;
        }
        input_seen_=sample.sample_seq; // an expired packet cannot later be replayed as fresh
        if (loss_stage(LOSS_OPERATOR,sample.age_ms)==LINK_STOP) {
            ++rejected_inputs_;
            if ((sample.flags & Circle) || !(sample.flags & Connected)) action_=STOP;
            if ((input_.flags & R1) && !(sample.flags & R1)) r1_released_=true;
            return false;
        }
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
        if (!p.read(req) || req.req_id <= request_ || req.action < ARM || req.action > CLEAR_FAULT)
            return false;
        request_ = req.req_id;
        if (action_ && req.action != STOP) return false;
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
    if (!isfinite(in.pose.x) || !isfinite(in.pose.y) || !isfinite(in.pose.yaw)) s.odometry_ok = false;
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
    const bool released=r1_released_;
    r1_released_ = false;
    s.options_start = s.local_manual;
    s.arm_requested = action_ == ARM && (!require_options_ || a.options);
    s.clear_fault = action_ == CLEAR_FAULT || s.local_manual;
    s.stop_requested |= action_ == STOP || (!s.local_manual && (in.degraded_flags & ESTIMATOR_FATAL));
    if (s.local_manual) {
        // The pad owns the start edge. No replayable ARM packet, trajectory
        // or upper-body state participates in this mode.
        s.odometry_ok=true;
        s.arm_requested=false;
        s.stop_requested |= (out_.op.state==OperationState::Running && !a.r1) ||
                            (released && out_.op.output_permitted);
    }
    const auto previous = out_.op.state;
    out_.reference = {};
    const bool active = queue_.evaluate(now, out_.reference);
    if (previous == OperationState::Ready && !mode_ && a.axes_neutral) {
        if (action_ == RUN_TELEOP || (action_ == RUN_TRAJ && active && a.r1)) mode_ = action_;
    }
    action_ = 0;
    s.teleop_enabled = s.local_manual || mode_ == RUN_TELEOP;
    s.trajectory_enabled = mode_ == RUN_TRAJ;
    if (s.trajectory_enabled && (!a.r1 || !a.axes_neutral)) s.stop_requested = true;
    // An uncovered queue is a missing command, never replay an expired segment.
    if (!s.trajectory_enabled) gap_since_=0;
    if (s.trajectory_enabled && !active && !gap_since_) {
        gap_since_=now;
        ++missed_chunks_;
    }
    const auto gap=gap_since_ ? loss_stage(LOSS_CHUNK,(now-gap_since_)/1000) : LINK_OK;
    if (gap==LINK_STOP || in.link==LINK_STOP) s.stop_requested=true;
    if (active) gap_since_=0;
    const bool brake=gap!=LINK_OK || in.link!=LINK_OK || loss_stage(LOSS_OPERATOR,age)!=LINK_OK;
    out_.op = controller_.step(now/1000, s);
    if (out_.op.start_accepted) require_options_ = false;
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
    if (!op.track_operator || !s.trajectory_enabled) out_.reference = {};
    const auto &v = in.twist;
    out_.state = {now, in.pose.x, in.pose.y, in.pose.yaw, v.vx_mps, v.vy_mps, v.omega_rad_per_s,
                  uint8_t(op.state), uint8_t(op.reason), uint8_t(op.motor_power_enable),
                  in.degraded_flags, out_.reference.chunk_seq};
    for (auto &acc : out_.steer_accel_dps2) acc = 0;
    if (!op.output_permitted) {
        recovering_=false;
        gap_since_=0;
        ik_ = {};
        out_.command = {};
        out_.derivative = {};
        out_.allocation = {};
        return out_;
    }
    if (previous!=OperationState::Starting && (!op.track_operator || brake || gap_since_)) {
        if (op.track_operator) recovering_=true;
        if (!op.track_operator || brake) {
            decelerate();
            // The allocation is already one step slower. Never extrapolate a
            // second braking step past zero or through a possible rejoin.
            if (brake || s.local_manual)
                for (auto &m:out_.allocation.modules) m.wheel_accel_rpm_per_s=0;
        } else {
            out_.derivative={};
            for (auto &m : out_.allocation.modules)
                m.steer_rate_deg_per_s=m.wheel_accel_rpm_per_s=0;
        }
        return out_;
    }

    const auto prior=out_.allocation;
    float wheel_limit=0;
    TrajectoryRef next{};
    bool preview = false;
    if (s.trajectory_enabled) {
        const auto &r = out_.reference;
        auto corr = correction(fb_, r.pose, in.pose);
        // Taper corrections into a planned stop only once inside the terminal
        // deadband so residual noise never chatters steering, while errors > 10 mm
        // still pull cleanly to the goal.
        const float speed = hypotf(r.twist.vx_mps,r.twist.vy_mps)
                          + kProjectModuleRadiusM*fabsf(r.twist.omega_rad_per_s);
        const float pos_err = hypotf(r.pose.x - in.pose.x, r.pose.y - in.pose.y);
        const float yaw_err = fabsf(atan2f(sinf(r.pose.yaw - in.pose.yaw), cosf(r.pose.yaw - in.pose.yaw)));
        const float end_pull = (pos_err > 0.008f || yaw_err > 0.012f) ? 1.0f : 0.0f;
        const float gain = fmaxf(end_pull, fminf(1.0f, speed/feedback_taper_mps));
        corr = {gain*corr.vx_mps, gain*corr.vy_mps, gain*corr.omega_rad_per_s};
        out_.command = add(r.twist, corr);
        out_.derivative = r.derivative;
        preview = queue_.evaluate(now+5000, next);
        next.twist = add(next.twist, corr);
    } else if (op.track_operator) {
        auto &cmd = out_.command;
        const float x = input_.vx-cmd.vx_mps, y = input_.vy-cmd.vy_mps;
        const float dw=input_.omega-cmd.omega_rad_per_s;
        float k=scale(hypotf(x,y),max_dv), w=limit(dw,max_dw);
        if (s.local_manual) {
            // Interpolate along the line segment between the two bounded
            // twists. Independent yaw and XY ramps could exceed the pad cap.
            k=fminf(k,scale(fabsf(dw),max_dw));
            w=k*dw;
            const float before=hypotf(cmd.vx_mps,cmd.vy_mps)+kProjectModuleRadiusM*fabsf(cmd.omega_rad_per_s);
            const float after=hypotf(input_.vx,input_.vy)+kProjectModuleRadiusM*fabsf(input_.omega);
            wheel_limit=fmaxf(before,after)*60/(6.28318530718f*kProjectWheelRadiusM);
        }
        out_.derivative = {k*x/dt, k*y/dt, w/dt};
        cmd = add(cmd, {k*x,k*y,w});
    }
    // DEV parallel steering at rest. Never put a nonzero velocity on
    // the wire for this operation. Wait for the previous twist to ramp out.
    const unsigned heading=input_.flags >> 6;
    if (s.local_manual && op.track_operator && a.r1 && !brake &&
        heading>=1 && heading<=902 && !input_.vx && !input_.vy && !input_.omega &&
        !out_.command.vx_mps && !out_.command.vy_mps && !out_.command.omega_rad_per_s) {

        for (int i=0;i<kDriveModuleCount;++i) {
            auto &m=out_.allocation.modules[i];
            const float prev=ik_.last_steer_unwrapped_deg[i];
            // 902 aligns to the three tangents without commanding spin.
            const auto &g=config_.modules[i];
            const float desired=heading==902 ? 90.f+atan2f(g.y_m,g.x_m)*57.29577951f
                                             : (int(heading)-451)*.2f;
            const float delta=remainderf(desired-prev,180.f);
            m={};
            m.steer_unwrapped_deg=prev+limit(delta,2.7f);
            m.held_at_zero_speed=true;
            ik_.last_steer_unwrapped_deg[i]=m.steer_unwrapped_deg;
            ik_.ramping[i]=false;
        }
        return out_;
    }
    coordinate_twist(config_, out_.command, out_.derivative, in.wheels, &ik_, &out_.allocation);
    for (int i = 0; i < kDriveModuleCount; ++i) {
        auto &m = out_.allocation.modules[i];
        m.steer_rate_deg_per_s = limit(m.steer_rate_deg_per_s, 540.0f);
        if (s.local_manual && op.track_operator) {
            const float end=m.wheel_rpm + dt*m.wheel_accel_rpm_per_s;
            if (fabsf(end)>wheel_limit)
                m.wheel_accel_rpm_per_s=(limit(end,wheel_limit)-m.wheel_rpm)/dt;
        }
    }
    if (preview) {
        CoordinatorState copy = ik_;
        CoordinatorOutput end;
        coordinate_twist(config_, next.twist, next.derivative, in.wheels, &copy, &end);
        for (int i = 0; i < kDriveModuleCount; ++i) {
            const auto &m = out_.allocation.modules[i];
            if (!m.held_at_zero_speed && !end.modules[i].held_at_zero_speed) {
                const float end_rate = limit(end.modules[i].steer_rate_deg_per_s, 540.0f);
                out_.steer_accel_dps2[i] = limit((end_rate - m.steer_rate_deg_per_s) / dt, 3600.0f);
            }
        }
    }
    if (recovering_) {
        recovering_=false;
        for (int i=0;i<kDriveModuleCount;++i) {
            auto &m=out_.allocation.modules[i];
            const auto &p=prior.modules[i];
            const float ds=m.steer_unwrapped_deg-p.steer_unwrapped_deg;
            const float dw=m.wheel_rpm-p.wheel_rpm;
            if (fabsf(ds)>2.7f || fabsf(dw)>10.f) {
                m.steer_unwrapped_deg=p.steer_unwrapped_deg+limit(ds,2.7f);
                m.wheel_rpm=p.wheel_rpm+limit(dw,10.f);
                m.steer_rate_deg_per_s=m.wheel_accel_rpm_per_s=out_.steer_accel_dps2[i]=0;
                ik_.last_steer_unwrapped_deg[i]=m.steer_unwrapped_deg;
                recovering_=true;
            }
        }
    }
    return out_;
}
} }
