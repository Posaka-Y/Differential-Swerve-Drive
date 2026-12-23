#pragma once
#include "control/central_rt_core.h"
#include <cassert>
#include <cmath>

using namespace dsd::central;
using namespace dsd::host;
using State = OperationState;
constexpr uint16_t idle = Connected | Neutral | R1;

struct Rig {
    CentralRtCore core{42};
    RtInputs in;
    Decoder decoder;
    Frame reply;
    uint64_t now = 0, epoch = 0;
    uint16_t seq = 0;
    explicit Rig(CentralFbConfig fb = {}, unsigned preview_ms = 0, unsigned lead_ms = 0) : core(42,fb) {
        assert(core.set_preview_ms(preview_ms));
        assert(core.set_lead_ms(lead_ms, lead_ms!=0));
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
