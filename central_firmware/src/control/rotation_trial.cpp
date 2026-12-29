#include "control/rotation_trial.h"
#include <math.h>

namespace dsd::central {
using namespace host;
namespace {
constexpr float max_omega=.25f;
constexpr float ground_rpm=max_omega*DSD_DRIVE_MODULE_RADIUS_M*60/(6.28318530718f*DSD_DRIVE_WHEEL_RADIUS_M);
constexpr float lifted_rpm=2.f*ground_rpm;
constexpr uint64_t ground_pulse_us=800000, lifted_pulse_us=1500000, align_us=6000000;
constexpr uint64_t await_start_us=90000000, ready_wait_us=30000000, total_trial_us=45000000;
constexpr uint64_t lifted_wheel_timeout_us=1200000, ground_wheel_timeout_us=700000;
float sign(unsigned i,uint8_t mask) { return mask&(1u<<i) ? -1.f : 1.f; }
float target_rpm(uint8_t kind) { return kind==Lifted ? lifted_rpm : ground_rpm; }
float overspeed_rpm(uint8_t kind) { return kind==Lifted ? 80.f : 40.f; }
float ramp_step_rpm(uint8_t kind) { return kind==Lifted ? 1.5f : 1.f; }
uint64_t pulse_duration(uint8_t kind) { return kind==Lifted ? lifted_pulse_us : ground_pulse_us; }
uint64_t wheel_timeout(uint8_t kind) { return kind==Lifted ? lifted_wheel_timeout_us : ground_wheel_timeout_us; }
bool power_off(const OperationOutputs &op) {
    return !op.motor_power_enable && !op.prepare_requested && !op.output_permitted;
}
bool idle(const OperationOutputs &op) {
    return op.state==OperationState::Off && power_off(op);
}
}

bool RotationTrial::select(const RotationSetup &req,uint64_t us,uint64_t boot,
                           const OperationOutputs &op,const PeerDiag &peers,const RtInputs &in)
{
    if (selected() || !idle(op) || !boot || req.central_boot!=boot ||
        req.epoch!=op.epoch || !req.nonce || req.kind<MotorCheck || req.kind>Ground ||
        req.reverse_mask>7 || (req.kind!=Ground && req.reverse_mask) ||
        peers.matched!=15 || memcmp(req.peers,peers.boots,sizeof req.peers) ||
        !in.safety.estop_ok || !in.safety.odometry_ok || !in.safety.drives_ok ||
        in.degraded_flags || in.safety.other_fault || in.safety.motors_ready) return false;
    if (req.kind==Ground && (validated!=Lifted || validated_epoch!=op.epoch ||
        memcmp(validated_peers,req.peers,sizeof validated_peers))) return false;
    for (unsigned i=0;i<3;i++) {
        const auto &w=in.wheels[i];
        if (!w.valid || !isfinite(w.steer_unwrapped_deg) ||
            (req.kind==Ground && !(fabsf(w.steer_unwrapped_deg-validated_angles[i])<=2))) return false;
    }
    setup=req;
    selected_at=us;
    ready_at=started_at=aligned_at=spin_at=input_at=last_sample=0;
    options=pressed=requested=finished=moving=hard_fault=false;
    status={us,req.nonce,req.kind,AwaitStart,req.reverse_mask,0,{},0};
    for (unsigned i=0;i<3;i++) {
        float angle=in.wheels[i].steer_unwrapped_deg;
        // The jig zero is radial on each unit. Choose the closest local
        // tangent on the stand. Keep that exact branch for the floor test.
        status.tangent_deg[i]=req.kind==Ground ? validated_angles[i] : 90+180*floorf((fabsf(angle)<2 ? 0.f : angle)/180);
        targets[i]={};
        targets[i].steer_unwrapped_deg=angle;
    }
    return true;
}

void RotationTrial::stop(Error e, bool hard)
{
    // A later hard fault must override an earlier controlled cancellation.
    const bool is_hard=hard || e==SteerError || e==ChangedPeer;
    if (!status.error || (is_hard && !hard_fault)) status.error=e;
    hard_fault |= is_hard;
    finished=false;
    status.phase=Braking;
    validated=0;
}

void RotationTrial::rebind(const OperationOutputs &op)
{
    if (!selected()) return;
    if (power_off(op)) status={};
    else stop(Cancelled);
}

bool RotationTrial::accept(const Packet &p,uint64_t us)
{
    if (p.header.type==TIME_SYNC) return true;
    ModeReq mode{};
    if (p.header.type==MODE_REQ && p.read(mode) && mode.action==STOP) {
        if (status.phase!=Complete && status.phase!=Aborted) stop(Cancelled);
        return true;
    }
    if (status.phase>=Braking) return false;
    if (p.header.type==MODE_REQ && p.read(mode)) {
        if (mode.action==ARM && status.phase==AwaitStart && !requested &&
            pressed && us>=input_at && us-input_at<40000) {
            requested=true;
            return true;
        }
        if (mode.action==RUN_TELEOP && status.kind!=MotorCheck && status.phase==AwaitHold)
            return true;
    } else if (p.header.type==TELEOP_INPUT) {
        TeleopInput t{};
        if (p.read(t) && t.sample_seq>last_sample && t.age_ms<40 && us>=t.age_ms*1000u && !t.vx && !t.vy &&
            (t.flags&Connected) && !(t.flags&~(Connected|Options|Neutral|R1)) &&
            ((t.omega==0 && (t.flags&Neutral)) ||
             (t.omega==max_omega && t.flags==(Connected|R1) && status.kind!=MotorCheck &&
              status.phase>=AwaitHold))) {
            input_at=us-t.age_ms*1000u;
            last_sample=t.sample_seq;
            pressed=options && t.flags==(Connected|Neutral|Options);
            options=t.flags==(Connected|Neutral);
            if ((status.phase==Aligning || status.phase==Spinning) && t.omega==0)
                stop(Cancelled);
            return true;
        }
    }
    stop(InvalidCommand);
    return false;
}

void RotationTrial::check(uint64_t us,const OperationOutputs &op,const PeerDiag &peers,RtInputs &in)
{
    using State=OperationState;
    status.time_us=us;
    if (status.phase==Complete || status.phase==Aborted) {
        in.safety.stop_requested=true;
        return;
    }
    const auto phase=status.phase;
    if (peers.matched!=15 || memcmp(setup.peers,peers.boots,sizeof setup.peers)) stop(ChangedPeer);
    if (in.degraded_flags || !in.safety.odometry_ok || !in.safety.drives_ok ||
        !in.safety.estop_ok || in.safety.other_fault) stop(Unhealthy);
    if (status.phase<=Preparing) {
        if (!(hypotf(in.twist.vx_mps,in.twist.vy_mps)<.01f) ||
            !(fabsf(in.twist.omega_rad_per_s)<.02f)) stop(Displacement);
        if (status.kind==Ground) for (unsigned i=0;i<3;i++)
            if (!(fabsf(in.wheels[i].steer_unwrapped_deg-status.tangent_deg[i])<=2)) stop(SteerError);
    }
    if (status.phase==AwaitStart && us-selected_at>=await_start_us) stop(MissedDeadline);
    if (started_at && status.phase<Braking &&
        (us-started_at>=total_trial_us || !input_at || us-input_at>=100000))
        stop(MissedDeadline);
    if (op.motor_power_enable) {
        if (!(hypotf(in.pose.x-origin.x,in.pose.y-origin.y)<.05f) ||
            !(fabsf(in.pose.yaw-origin.yaw)<(status.kind==Ground ? .30f : .05f)) ||
            !(fabsf(in.twist.omega_rad_per_s)<.55f))
            stop(Displacement);
        if (status.kind==Ground && in.pose.yaw-origin.yaw<-.025f) stop(WrongYaw);
        if (op.state==State::Ready && ready_at && us-ready_at>=ready_wait_us) stop(MissedDeadline);
        for (unsigned i=0;i<3;i++) {
            const auto &wheel=in.wheels[i];
            float speed=wheel.wheel_rpm*sign(i,status.reverse_mask);
            if (!wheel.valid || !(fabsf(speed)<overspeed_rpm(status.kind)) ||
                (status.kind==MotorCheck && fabsf(speed)>3)) stop(WheelError,true);
            if (op.output_permitted &&
                !(fabsf(targets[i].steer_unwrapped_deg-wheel.steer_unwrapped_deg)<10)) stop(SteerError,true);
            if (phase==Spinning) {
                if (fabsf(wheel.steer_unwrapped_deg-status.tangent_deg[i])>3) stop(SteerError,true);
                if (speed< -5) stop(WheelError,true);
                else if (us-spin_at>wheel_timeout(status.kind) && speed<5)
                    stop(WheelError,status.kind==Ground);
            }
        }
        if (status.phase==Spinning && status.kind==Ground &&
            us-spin_at>550000 && in.pose.yaw-origin.yaw<.02f) stop(WrongYaw);
        if (status.phase==Aligning && us-aligned_at>=align_us) stop(MissedDeadline);
    }
    if (status.phase==Braking) {
        in.safety.stop_requested=true;
        if (op.motor_power_enable && hard_fault)
            in.safety.other_fault=true;
    }
}

void RotationTrial::apply(uint64_t us,const OperationOutputs &op,const RtInputs &in)
{
    using State=OperationState;
    if (status.phase==Complete || status.phase==Aborted) return;
    if (op.start_accepted) {
        validated=0;
        started_at=us;
        origin=in.pose;
        status.phase=Preparing;
    }
    if (op.state==State::Fault || op.start_rejected) stop(StartFailed);
    if (op.state==State::Fault || (idle(op) && (started_at || requested || status.phase==Braking))) {
        if (finished && !status.error && idle(op) && op.reason==OperationReason::StopRequested) {
            status.phase=Complete;
            validated=status.kind;
            validated_epoch=op.epoch;
            memcpy(validated_peers,setup.peers,sizeof validated_peers);
            memcpy(validated_angles,status.tangent_deg,sizeof validated_angles);
        } else {
            if (!status.error) stop(StartFailed);
            status.phase=Aborted;
        }
        return;
    }
    if (!op.output_permitted) return;
    if (!ready_at && op.state==State::Ready) {
        ready_at=us;
        for (unsigned i=0;i<3;i++) targets[i].steer_unwrapped_deg=in.wheels[i].steer_unwrapped_deg;
        status.phase=AwaitHold;
    }
    if (op.state==State::Stopping || (moving && !op.track_operator)) {
        if (status.phase!=Braking) stop(Cancelled);
    }
    if (status.kind==MotorCheck && status.phase==AwaitHold && us-ready_at>=300000) {
        finished=true;
        status.phase=Braking;
    }
    if (op.track_operator && status.phase==AwaitHold && status.kind!=MotorCheck) {
        aligned_at=us;
        moving=true;
        status.phase=Aligning;
    }
    if (status.phase==Aligning) {
        bool settled=true;
        for (unsigned i=0;i<3;i++) {
            float &a=targets[i].steer_unwrapped_deg;
            a+=fminf(.20f,fmaxf(-.20f,status.tangent_deg[i]-a)); // 40 deg/s at 200 Hz
            settled &= a==status.tangent_deg[i] &&
                       fabsf(a-in.wheels[i].steer_unwrapped_deg)<2 && fabsf(in.wheels[i].wheel_rpm)<3;
        }
        if (!settled) spin_at=0;
        else if (!spin_at) spin_at=us;
        else if (us-spin_at>=150000) { spin_at=us; status.phase=Spinning; }
    }
    if (status.phase==Spinning && us-spin_at>=pulse_duration(status.kind)) {
        finished=true;
        status.phase=Braking;
    }
    // The drive interpolates from the beginning of each 5 ms segment.
    // Clamp the endpoint first, including the fractional last increment.
    const float begin=status.wheel_rpm;
    const float step_rpm=ramp_step_rpm(status.kind);
    const float end=status.phase==Spinning ? fminf(target_rpm(status.kind),begin+step_rpm)
                                           : fmaxf(0.f,begin-step_rpm);
    for (unsigned i=0;i<3;i++) {
        const float direction=sign(i,status.reverse_mask);
        targets[i].wheel_rpm=begin*direction;
        targets[i].wheel_accel_rpm_per_s=(end-begin)*200.f*direction;
    }
    status.wheel_rpm=end;
}
}
