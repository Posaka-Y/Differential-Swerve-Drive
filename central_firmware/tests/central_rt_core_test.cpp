#include "rt_test_rig.h"
#include <initializer_list>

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

void stationary_hold_test(unsigned lead=0)
{
    Rig rig(trajectory_feedback,lead,lead);
    rig.ready();
    rig.mode(RUN_TRAJ);
    uint32_t seq = 0;
    auto step = [&](float speed = 0.f) -> const RtOutput & {
        rig.pad();
        auto c = chunk(++seq,rig.epoch,rig.now,speed);
        assert(rig.send(TRAJECTORY_CHUNK,&c,c.size()));
        return rig.tick(State::Running);
    };
    for (float error : {.008f, .010f}) {
        rig.in.pose.x = .011f;
        assert(step().command.vx_mps < 0);
        rig.in.pose.x = error;
        assert(!step().command.vx_mps);
        rig.in.pose.x = .012f;
        assert(!step().command.vx_mps);
        rig.in.pose.x = .0121f;
        assert(step().command.vx_mps < 0);
    }
    // R14 floor stop. A simple static-friction threshold separates a
    // commanded restart from actual displacement in this 5 s window.
    float x = .0046f;
    for (int i = 0; i < 1000; ++i) {
        // Include a brief measurement excursion into the hysteresis band.
        rig.in.pose.x = x + (i >= 500 && i < 520 ? .005f : 0.f);
        const auto &o = step();
        for (const auto &m : o.allocation.modules)
            assert(m.wheel_rpm == 0 && m.held_at_zero_speed);
        const auto &v = o.command;
        assert(!v.vx_mps && !v.vy_mps && !v.omega_rad_per_s);
        if (std::abs(v.vx_mps) > .005f) x += .005f*v.vx_mps;
    }
    assert(x == .0046f);
    rig.in.pose.x = .012f;
    assert(!step().command.vx_mps);
    rig.in.pose.x = .013f;
    for (int i = 0; i < 300; ++i) {
        const float vx = step().command.vx_mps;
        assert(vx <= 0);
        rig.in.pose.x += .005f*vx;
    }
    assert(rig.in.pose.x > 0 && rig.in.pose.x <= .010f);
    rig.in.pose.x = .013f;  // release before testing the entry speed limit
    rig.in.twist.vx_mps = .021f;
    step();
    rig.in.pose.x = .009f;
    assert(step().command.vx_mps < 0);  // not yet settled
    rig.in.twist = {};
    rig.in.pose.x = .0046f;
    step();
    rig.in.pose.yaw = .016f;
    assert(!step().command.omega_rad_per_s);
    rig.in.pose.yaw = .018f;
    assert(step().command.omega_rad_per_s < 0);
    rig.in.pose.yaw = 0;
    step();
    rig.in.pose.x = .009f;
    assert(step(.1f).command.vx_mps < .1f);
}

void preview_test(unsigned ms, unsigned duration)
{
    Rig rig(trajectory_feedback, ms);
    assert(!rig.core.set_preview_ms(40));
    rig.ready();
    rig.mode(RUN_TRAJ);
    rig.pad();
    auto c = chunk(1,rig.epoch,rig.now,.5f);
    c.segments[0].duration_us=duration;
    rig.in.twist.vx_mps=.4f;
    assert(rig.send(TRAJECTORY_CHUNK,&c,c.size()));
    const auto &out=rig.tick(State::Running);
    const auto expected=.5f+(duration>ms*1000 ? .1f*ms*.001f*trajectory_feedback.kp_xy : 0.f);
    assert(fabsf(out.command.vx_mps-expected)<1e-5f);
    assert(out.reference.pose.x==0 && out.reference.twist.vx_mps==.5f);
}

void lead_test()
{
    CentralRtCore unbound(7);
    assert(!unbound.set_lead_ms(39));
    Rig rig({},40,40);
    assert(!rig.core.set_lead_ms(0));
    rig.ready();
    rig.mode(RUN_TRAJ);
    rig.pad();
    auto a=chunk(1,rig.epoch,rig.now,.5f);
    a.segments[0].ax=1;
    auto b=chunk(2,rig.epoch,rig.now+20000,.52f);
    b.segments[0].duration_us=100000;
    b.segments[0].x=.0112f;
    b.segments[0].ax=1;
    b.segments[0].yaw=.001f;
    assert(rig.send(TRAJECTORY_CHUNK,&a,a.size()));
    assert(rig.send(TRAJECTORY_CHUNK,&b,b.size()));
    assert(rig.tick(State::Running).command.vx_mps==.5f);
    assert(!rig.core.using_lead());
    for (int i=1;i<=8;i++) {
        rig.pad();
        const auto &o=rig.tick(State::Running);
        assert(rig.core.using_lead());
        assert(o.reference.chunk_seq==(i<4 ? 1u : 2u));
        assert(o.state.applied_chunk_seq==o.reference.chunk_seq);
        assert(fabsf(o.command.vx_mps-o.reference.twist.vx_mps-fminf(.04f,i*.008f))<1e-5f);
    }
    rig.in.degraded_flags=J4_INCONSISTENT;
    for (int i=0;i<6;i++) {
        rig.pad();
        const auto &o=rig.tick(State::Running);
        assert(!rig.core.using_lead());
        assert(fabsf(o.command.vx_mps-o.reference.twist.vx_mps-fmaxf(0,.032f-i*.008f))<1e-5f);
    }
    rig.in.degraded_flags=0;
    rig.pad();
    rig.tick(State::Running);
    assert(rig.core.using_lead());
    rig.pad();
    const auto &last=rig.tick(State::Running); // end is exclusive
    assert(!rig.core.using_lead());
    assert(fabsf(last.command.vx_mps-last.reference.twist.vx_mps)<1e-5f);
    rig.mode(STOP);
    rig.tick(State::Stopping);
    assert(!rig.core.using_lead());

    for (int i=0;i<6;i++) {
        TrajectoryChunkQueue q;
        auto c=b;
        auto &p=c.segments[0];
        if (i==0) p.x+=.01f;
        if (i==1) p.yaw+=.01f;
        if (i==2) p.vx+=.02f;
        if (i==3) p.ax+=.2f;
        if (i==4) p.alpha=.1f;
        if (i==5) a.segments[0].duration_us=19999;
        assert(q.push(a,a.t0_us) && q.push(c,a.t0_us));
        assert(!q.continuous_translation(a.t0_us,a.t0_us+40000));
    }
}

void lead_derivative_test()
{
    Rig rig({},40,40);
    rig.ready();
    rig.mode(RUN_TRAJ);
    auto c=chunk(1,rig.epoch,rig.now,.5f);
    c.segments[0].duration_us=120000;
    c.segments[0].jx=4;
    assert(rig.send(TRAJECTORY_CHUNK,&c,c.size()));
    for (int i=0;i<=6;i++) {
        rig.pad();
        const auto &o=rig.tick(State::Running);
        const float t=.005f*i+(i ? .04f : 0);
        assert(fabsf(o.command.vx_mps-(.5f+2*t*t))<1e-5f);
        assert(fabsf(o.derivative.ax_mps2-4*t)<1e-5f);
        assert(fabsf(o.reference.derivative.ax_mps2-.02f*i)<1e-5f);
    }
    rig.pad(Connected|Neutral);
    const auto &o=rig.tick(State::Stopping);
    assert(!rig.core.using_lead() && !o.state.applied_chunk_seq);
    assert(o.command.vx_mps<.5f);
}

int main()
{
    lead_derivative_test();
    lead_test();
    stationary_hold_test(40);
    preview_test(0,60000);
    preview_test(20,60000);
    preview_test(40,60000);
    preview_test(40,40000);
    RtInputs observed{};
    observed.pose = {1, 2, 1.57079633f};
    observed.twist = {1, 0, 0};
    auto projected = pose_at_tick(observed, 10000, 20000);
    assert(fabsf(projected.x-1)<1e-6f && fabsf(projected.y-2.01f)<1e-6f);
    for (auto stamp : {0, 9000, 20000, 21000})
        assert(pose_at_tick(observed, stamp, 20000).y==2);
    observed.degraded_flags = J4_INCONSISTENT;
    assert(pose_at_tick(observed, 10000, 20000).y==2);
    stationary_hold_test();
    auto track = [](CentralFbConfig fb, float speed) {
        Rig rig(fb);
        rig.ready();
        rig.in.twist = {.2f,.4f,-1.f};
        auto c = chunk(1,rig.epoch,rig.now,speed);
        assert(rig.send(TRAJECTORY_CHUNK,&c,c.size()));
        rig.mode(RUN_TRAJ);
        return rig.tick(State::Running).command;
    };
    const auto pd = track({1,1,1,1,.15f,.08f,.2f},.4f);
    assert(std::abs(pd.vx_mps-.43f)<1e-6f && std::abs(pd.vy_mps+.06f)<1e-6f);
    assert(std::abs(pd.omega_rad_per_s-.08f)<1e-6f);
    const auto bounded = track({1,1,.02f,.03f,.15f,.08f,.2f},.4f);
    assert(std::abs(std::hypot(bounded.vx_mps-.4f,bounded.vy_mps)-.02f)<1e-6f);
    assert(bounded.omega_rad_per_s==.03f);
    const auto open = track({0,0,1,1,.15f,.08f,.2f},.4f);
    assert(open.vx_mps==.4f && !open.vy_mps && !open.omega_rad_per_s);
    const auto rest = track({1,1,1,1,.15f,.08f,.2f},0);
    assert(!rest.vx_mps && !rest.vy_mps && !rest.omega_rad_per_s);

    Rig batch;
    batch.in.safety.estop_ok=false;
    batch.tick(State::Fault);
    batch.in.safety.estop_ok=true;
    batch.pad();
    batch.mode(CLEAR_FAULT);
    batch.mode(ARM);
    assert(!batch.tick(State::Off).op.start_accepted);
    assert(batch.tick(State::Off).op.start_accepted);
    Rig cancel;
    cancel.pad();
    cancel.tick(State::Off);
    cancel.mode(CLEAR_FAULT);
    cancel.mode(ARM);
    cancel.mode(STOP);
    cancel.tick(State::Off);
    assert(!cancel.tick(State::Off).op.start_accepted);
    Rig teleop;
    teleop.ready();
    teleop.mode(CLEAR_FAULT);
    teleop.mode(RUN_TELEOP);
    teleop.tick(State::Ready);
    teleop.tick(State::Ready);
    teleop.pad(Connected|R1,1);
    teleop.tick(State::Running);
    Rig timeout;
    timeout.run();
    for (int i=1;i<30;i++) timeout.tick(State::Running);
    timeout.tick(State::Stopping);
    timeout.settle();
    timeout.run();
    queue_test();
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
    for (int i = 1; i < 12; ++i) r.tick(State::Running);
    const float steer = o.allocation.modules[0].steer_unwrapped_deg;
    r.in.wheels[0].steer_unwrapped_deg = 33;
    float v = .4f;
    for (int i = 0; i < 22; ++i) {
        const auto &stop = r.tick(State::Stopping);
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
    assert(!upper_rig.tick(State::Fault).upper.flags);
    upper_rig.in.degraded_flags=0;
    upper_rig.tick(State::Fault);
    upper_rig.mode(CLEAR_FAULT);
    upper_rig.tick(State::Off);
}
