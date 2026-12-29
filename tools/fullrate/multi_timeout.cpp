// DEV9 の既存テスト用 Rig と同じ入出力で local_manual の入力途絶を確認。
#include "control/central_rt_core.h"
#include <cassert>

using namespace dsd::central;
using namespace dsd::host;

int main() {
    CentralRtCore core{42};
    assert(core.bind_source(7, 1));
    RtInputs in;
    auto &s = in.safety;
    s.local_manual = s.estop_ok = s.drives_ok = s.odometry_ok = true;
    s.configuration_ok = s.motors_ready = true;
    for (auto &w : in.wheels) w = {12, 0, true};
    uint64_t now = 0;
    uint16_t seq = 0;
    Decoder decoder;
    auto pad = [&](uint16_t flags, float vx = 0.f) {
        TeleopInput input{uint32_t(++seq), 0, flags, vx, 0, 0};
        Frame frame, reply;
        Packet packet;
        assert(encode(TELEOP_INPUT, seq, &input, sizeof input, frame));
        bool accepted = false;
        for (size_t i = 0; i < frame.size; ++i)
            if (decoder.push(frame.bytes[i], packet))
                accepted = core.ingest(packet, now, now + 10, reply);
        assert(accepted);
    };
    using State = OperationState;
    auto tick = [&](State state) {
        auto op = core.step(now, in).op;
        assert(op.state == state);
        now += 5000;
        return op;
    };
    const auto neutral = Connected | Neutral;
    pad(neutral);
    tick(State::Off);
    pad(neutral | Options);
    assert(tick(State::Off).start_accepted);
    s.prepared_epoch = 1;
    tick(State::Starting);
    tick(State::Starting);
    pad(neutral);
    tick(State::Ready);
    pad(neutral);
    tick(State::Ready);
    pad(neutral | R1);
    tick(State::Ready);
    pad(Connected | R1, .1f);
    tick(State::Running);
    for (int i = 1; i < 30; ++i) tick(State::Running);
    assert(tick(State::Stopping).reason == OperationReason::InputLost);
    pad(neutral | R1);
    tick(State::Stopping);
    s.stop_confirmed = true;
    assert(!tick(State::Off).motor_power_enable);
    pad(neutral | R1);
    assert(!tick(State::Off).prepare_requested);
}
