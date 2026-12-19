#include "control/central_rt_core.h"
#include <cassert>
#include <cmath>
#include <initializer_list>

using namespace dsd::central;
using namespace dsd::host;
using State = OperationState;
constexpr uint16_t idle = Connected | Neutral | R1;

TrajectoryChunk chunk(uint32_t seq, uint64_t epoch, uint64_t now, float vx)
{
    TrajectoryChunk c{};
    c.chunk_seq = seq;
    c.epoch = epoch;
    c.t0_us = now;
    c.segment_count = 1;
    c.segments[0].duration_us = 60000;
    c.segments[0].vx = vx;
    return c;
}

struct Rig {
    CentralRtCore core{42};
    RtInputs in;
    Decoder decoder;
    Frame reply;
    uint64_t now = 0, epoch = 0;
    uint16_t seq = 0;
    Rig() {
        assert(core.bind_source(7,1));
        auto &s = in.safety;
        s.estop_ok = s.drives_ok = s.odometry_ok = s.configuration_ok = s.motors_ready = true;
        for (auto &w : in.wheels) w = {12,0,true};
    }
    bool send(Type type, const void *data, size_t n) {
        Frame f;
        Packet p;
        assert(encode(type,++seq,data,n,f));
        for (size_t i = 0; i < f.size; ++i)
            if (decoder.push(f.bytes[i],p)) return core.ingest(p,now,now+10,reply);
        return false;
    }
    void pad(uint16_t flags = idle, float vx = 0) {
        TeleopInput input{uint32_t(seq+1),0,flags,vx,0,0};
        assert(send(TELEOP_INPUT,&input,sizeof(input)));
    }
    void mode(Action action) {
        ModeReq req{action,uint32_t(seq+1)};
        assert(send(MODE_REQ,&req,sizeof(req)));
        assert(!send(MODE_REQ,&req,sizeof(req)));
    }
    const RtOutput &tick(State state) {
        const auto &o = core.step(now,in);
        assert(o.op.state == state && o.op.motor_power_enable == (state != State::Off && state != State::Fault));
        assert(o.state.central_time_us == now && o.state.op_state == uint8_t(state));
        now += 5000;
        return o;
    }
    void ready() {
        pad();
        tick(State::Off);
        pad(idle|Options);
        mode(ARM);
        const auto &o = tick(State::Off);
        ++epoch;
        assert(o.op.start_accepted && o.op.prepare_requested && o.op.epoch == epoch);
        in.safety.prepared_epoch = epoch;
        tick(State::Starting);
        tick(State::Starting);
        pad();
        assert(tick(State::Ready).allocation.modules[0].steer_unwrapped_deg == 12);
    }
    void run() {
        ready();
        mode(RUN_TELEOP);
        tick(State::Ready);
        pad(Connected|R1,1);
        assert(std::abs(tick(State::Running).command.vx_mps-.02f)<1e-6f);
    }
    void settle() {
        in.safety.stop_confirmed = true;
        tick(State::Off);
        in.safety.stop_confirmed = false;
    }
};

void queue_test()
{
    TrajectoryChunkQueue q;
    auto a = chunk(1,1,10000,1);
    auto &s = a.segments[0];
    s.ax = 2;
    s.jx = 6;
    s.omega = 1;
    assert(q.push(a,0));
    auto b = chunk(3,1,40000,2);
    assert(q.push(b,15000));
    assert(!q.push(b,15000));
    b.chunk_seq = 2;
    assert(!q.push(b,15000));
    b.chunk_seq = 4;
    assert(!q.push(b,40001));
    b.segments[0].vx = NAN;
    assert(!q.push(b,20000));
    TrajectoryRef r{};
    assert(!q.evaluate(9999,r));
    assert(q.evaluate(20000,r) && r.chunk_seq == 1);
    assert(std::abs(r.pose.x-.010101f)<1e-7f);
    assert(std::abs(r.twist.vx_mps-1.0203*std::cos(.01))<1e-6);
    assert(std::abs(r.derivative.ay_mps2+2.06*std::sin(.01)+r.twist.vx_mps)<1e-6);
    assert(q.evaluate(39999,r) && r.chunk_seq == 1);
    assert(q.evaluate(40000,r) && r.chunk_seq == 3 && r.twist.vx_mps == 2);
    assert(!q.evaluate(100000,r));
}

// Inject at the policy boundary. Peripheral/codec injections are separate
// tests. Every table entry must see exactly one miss at a nominal interval
// without changing the real controller's state or target relative to a twin.
static void single_misses()
{
    for (unsigned i=0; i<LOSS_COUNT; ++i) {
        const auto route=static_cast<loss_route_t>(i);
        for (State phase : {State::Off, State::Starting, State::Running, State::Stopping}) {
            Rig r;
            if (phase==State::Starting) {
                r.pad(); r.tick(State::Off);
                r.mode(ARM); r.tick(State::Off);
                r.in.safety.prepared_epoch=1;
                r.tick(phase);
            } else if (phase!=State::Off) {
                r.run();
                if (phase==State::Stopping) { r.mode(STOP); r.tick(phase); }
            }
            Rig healthy=r;
            loss_watch_t watch{};
            const unsigned period=loss_limits[i].brake_ms/2;
            for(unsigned n=1; n<=2; ++n) {
                r.in.link=loss_sample(&watch,route,period*n,n==2);
                const auto &a=r.tick(phase), &b=healthy.tick(phase);
                assert(watch.failures==1 && a.op.reason==b.op.reason);
                for (int j=0;j<3;++j) {
                    const auto &x=a.allocation.modules[j], &y=b.allocation.modules[j];
                    assert(x.steer_unwrapped_deg==y.steer_unwrapped_deg && x.wheel_rpm==y.wheel_rpm);
                }
            }
        }
    }
}

int main()
{
    queue_test();
    single_misses();
    {
        Rig r;
        r.run();
        TeleopInput late{500,150,Connected|R1,-1,0,0};
        assert(!r.send(TELEOP_INPUT,&late,sizeof late));
        late.age_ms=0;
        assert(!r.send(TELEOP_INPUT,&late,sizeof late));
        --late.sample_seq;
        assert(!r.send(TELEOP_INPUT,&late,sizeof late));
        assert(r.tick(State::Running).command.vx_mps>0);
        for (int i=2;i<30;++i) r.tick(State::Running);
        assert(r.tick(State::Stopping).op.reason==OperationReason::InputLost);
    }
    {
        // DEV1, no odometer. A translation/yaw swap must respect the
        // requested .3 m/s at both endpoints of every CAN segment.
        Rig dev;
        dev.in.safety.local_manual=true;
        dev.in.safety.odometry_ok=false;
        dev.in.degraded_flags=ESTIMATOR_FATAL;
        dev.ready();
        for (int i=0;i<180;i++) {
            const bool spin=(i/45)%2;
            TeleopInput u{uint32_t(dev.seq+1),0,Connected|R1,spin?0.f:.3f,0,spin?1.2f:0.f};
            assert(dev.send(TELEOP_INPUT,&u,sizeof u));
            for (const auto &m:dev.tick(State::Running).allocation.modules) {
                for(float t:{0.f,.005f}) {
                    const float rpm=m.wheel_rpm+t*m.wheel_accel_rpm_per_s;
                    assert(std::abs(rpm)*6.2831853f*kProjectWheelRadiusM/60<=.30001f);
                }
            }
        }
    }
    for (unsigned delay : {20u,50u,100u}) {
        Rig paused;
        paused.ready();
        auto c=chunk(1,paused.epoch,paused.now,.8f);
        assert(paused.send(TRAJECTORY_CHUNK,&c,c.size()));
        paused.mode(RUN_TRAJ);
        for(unsigned i=0;i<12;++i) { paused.pad(); paused.tick(State::Running); }
        for(unsigned i=0;i<delay;i+=5) {
            auto &o=paused.tick(State::Running);
            assert(!o.state.applied_chunk_seq);
            if(i>=30) assert(o.command.vx_mps<.8f);
        }
        paused.pad();
        c=chunk(2,paused.epoch,paused.now,2.f);
        assert(paused.send(TRAJECTORY_CHUNK,&c,c.size()));
        assert(paused.tick(State::Running).allocation.modules[0].wheel_rpm<246.f);
    }
    {
        Rig t;
        LedTheme on{1,1}, invalid{2,2};
        assert(!t.core.led_theme(0));
        assert(!t.send(LED_THEME,&on,sizeof(on)-1));
        assert(t.send(LED_THEME,&on,sizeof(on)));
        t.now=599999;
        assert(t.core.led_theme(t.now));
        assert(!t.send(LED_THEME,&on,sizeof(on)));
        assert(!t.send(LED_THEME,&invalid,sizeof(invalid)));
        assert(!t.core.led_theme(600000));
        assert(t.core.bind_source(7,2) && !t.core.led_theme(t.now));
        assert(t.send(LED_THEME,&on,sizeof(on)));
        t.run();
        for (unsigned i=0;i<32;i++) {
            ++on.seq;
            assert(t.send(LED_THEME,&on,sizeof(on)));
            const auto &out=t.core.step(t.now,t.in);
            if (i==31) assert(out.op.state==State::Stopping && out.op.reason==OperationReason::InputLost);
            t.now+=5000;
        }
    }
    Rig r;
    for (int i = 0; i < 10; ++i) {
        r.run();
        r.mode(STOP);
        r.tick(State::Stopping);
        r.settle();
    }
    r.run();
    assert(r.core.bind_source(7,2));
    r.pad(idle|Options);
    r.tick(State::Stopping);
    r.settle();
    for (int i = 0; i < 3; ++i) {
        r.pad(idle|Options);
        r.mode(ARM);
        assert(!r.tick(State::Off).op.prepare_requested);
    }
    r.pad();
    r.tick(State::Off);
    r.pad(Connected|R1|Options,1);
    r.mode(ARM);
    assert(!r.tick(State::Off).op.prepare_requested);
    r.run();
    r.in.safety.estop_ok = false;
    r.tick(State::Fault);
    r.in.safety.estop_ok = true;
    r.tick(State::Fault);
    r.mode(CLEAR_FAULT);
    r.tick(State::Off);
    r.run();
    for (int i = 1; i < 30; ++i) r.tick(State::Running);
    assert(r.tick(State::Stopping).op.reason == OperationReason::InputLost);
    r.settle();
    assert(r.core.bind_source(7,3));

    TimeSyncReq req{123};
    assert(r.send(TIME_SYNC,&req,sizeof(req)));
    Packet p{};
    for (size_t i = 0; i < r.reply.size; ++i) r.decoder.push(r.reply.bytes[i],p);
    TimeSyncResp sync;
    assert(p.read(sync) && sync.host_tx_ns == 123 && sync.central_rx_us == r.now && sync.central_tx_us == r.now+10);
    r.ready();
    auto c = chunk(1,r.epoch-1,r.now,.4f);
    assert(!r.send(TRAJECTORY_CHUNK,&c,c.size()));
    ++c.epoch;
    assert(r.send(TRAJECTORY_CHUNK,&c,c.size()));
    r.mode(RUN_TRAJ);
    const auto &o = r.tick(State::Running);
    Frame state;
    assert(r.core.emit_state_fast(1,state));
    for (size_t i = 0; i < state.size; ++i) r.decoder.push(state.bytes[i],p);
    StateFast fast;
    assert(p.header.type == STATE_FAST && p.read(fast) && fast.applied_chunk_seq == 1 && fast.motor_en);
    for (int i = 1; i < 12; ++i) { r.pad(); r.tick(State::Running); }
    const float steer = o.allocation.modules[0].steer_unwrapped_deg;
    r.in.wheels[0].steer_unwrapped_deg = 33;
    float v = .4f;
    for (int i = 0; i < 31; ++i) {
        r.pad();
        const auto &stop = r.tick(i<30 ? State::Running : State::Stopping);
        assert(stop.command.vx_mps <= v && v-stop.command.vx_mps < .02001f);
        assert(stop.allocation.modules[0].steer_unwrapped_deg == steer);
        v = stop.command.vx_mps;
    }
    assert(v == 0);
    r.settle();

    // R1 released and re-held with a pushed stick inside one control step: the release is
    // latched, so the re-hold needs neutral sticks again (no Running from the stale arm).
    Rig latch;
    latch.run();
    latch.pad(Connected|Neutral);
    latch.pad(Connected|R1,1);
    latch.tick(State::Ready);
    latch.pad(Connected|R1,1);
    latch.tick(State::Ready);
    latch.pad(idle);
    latch.tick(State::Ready);
    latch.pad(Connected|R1,1);
    latch.tick(State::Running);
    latch.mode(STOP);
    latch.tick(State::Stopping);
    latch.settle();

    Rig upper_rig;
    UpperGoal goal{17.5f,-32,-125, CAN1_GRIP_OPEN,1};
    assert(!upper_rig.send(UPPER_GOAL,&goal,sizeof(goal)));
    upper_rig.run();
    assert(upper_rig.send(UPPER_GOAL,&goal,sizeof(goal)));
    // Driving: no motion goal; unhomed, so the upper body is simply disabled.
    RtOutput u = upper_rig.tick(State::Running);
    assert(!u.upper.flags && !u.upper_motion);
    // R1 released: Ready but still decelerating. Measured stillness alone is not enough
    // (zero drive command and 100 ms continuous stop are required).
    int settle = 0;
    do {
        upper_rig.pad(Connected|Neutral);  // R1 released
        assert(upper_rig.send(UPPER_GOAL,&goal,sizeof(goal)));
        u = upper_rig.tick(State::Ready);
        ++settle;
    } while (!u.upper_motion && settle < 40);
    assert(settle >= 21 && settle <= 23);
    assert(!u.command.vx_mps && u.upper.flags == (CAN1_ENABLE|CAN1_HOME));
    assert(u.upper.z_01mm == 175 && u.upper.r_01mm == -320);
    assert(u.upper.theta_01deg == -1250 && u.upper.gripper_cmd == CAN1_GRIP_OPEN);
    assert(upper_rig.core.emit_upper_state(2,upper_rig.now,{175,-320,-1250,0x21,3},state));
    for (size_t i = 0; i < state.size; ++i) upper_rig.decoder.push(state.bytes[i],p);
    UpperState upper;
    assert(p.header.type == UPPER_STATE && p.read(upper) && upper.time_us == upper_rig.now);
    assert(upper.z_mm == 17.5f && upper.limits == 1 && upper.gripper == 2 && upper.guard == 3);
    --upper_rig.seq;
    assert(!upper_rig.send(UPPER_GOAL,&goal,sizeof(goal)));
    // In upper mode R1 and a stick never drive.
    upper_rig.pad(idle);
    upper_rig.tick(State::Ready);
    upper_rig.pad(Connected|R1,1);
    assert(upper_rig.send(UPPER_GOAL,&goal,sizeof(goal)));
    u = upper_rig.tick(State::Ready);
    assert(u.upper_motion && !u.command.vx_mps);
    // Base pushed: leave upper mode at once. Homed upper body holds its measured pose.
    upper_rig.in.upper = {true,100,-300,-1250,2};
    upper_rig.in.twist = {0.02f,0,0};
    assert(upper_rig.send(UPPER_GOAL,&goal,sizeof(goal)));
    u = upper_rig.tick(State::Ready);
    const uint32_t hold = u.upper_hold_seq;
    assert(!u.upper_motion && hold == 1);
    assert(u.upper.flags == CAN1_ENABLE && u.upper.z_01mm == 100 && u.upper.r_01mm == -300 &&
           u.upper.gripper_cmd == CAN1_GRIP_HOLD);
    // Unhomed or homing: no hold, disabled.
    upper_rig.in.upper.state_guard = 1;
    upper_rig.pad();
    assert(!upper_rig.tick(State::Ready).upper.flags);
    upper_rig.in.upper.state_guard = 0x82;  // ready with the Z-R guard active still holds
    upper_rig.in.twist = {};
    // Drive waits for the hold-frame acknowledgement.
    for (int i = 0; i < 4; ++i) {
        upper_rig.pad(idle);
        upper_rig.tick(State::Ready);
        upper_rig.pad(Connected|R1,1);
        assert(upper_rig.tick(State::Ready).upper.flags == CAN1_ENABLE);
    }
    upper_rig.in.upper_hold_ack = hold;
    upper_rig.pad(idle);
    upper_rig.tick(State::Ready);
    upper_rig.pad(Connected|R1,1);
    u = upper_rig.tick(State::Running);
    assert(!u.upper_motion && u.upper.flags == CAN1_ENABLE);  // holding while driving
    // A fresh goal while driving never re-enters upper mode.
    assert(upper_rig.send(UPPER_GOAL,&goal,sizeof(goal)));
    upper_rig.pad(Connected|R1,1);
    assert(!upper_rig.tick(State::Running).upper_motion);
    upper_rig.in.degraded_flags = ESTIMATOR_FATAL;
    assert(!upper_rig.tick(State::Stopping).upper.flags);
    upper_rig.settle();
}
