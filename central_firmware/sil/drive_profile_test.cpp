// Use the actual V3 bridge including its per-tick FF override. No Isaac runtime.
#include "v3_isaac_bridge.cpp"
#include <cassert>
#include <cstring>

extern "C" {
void can_init(drive_app_t *, drive_io_t, uint8_t, uint64_t);
void can_init_v2_tune(drive_app_t *, drive_io_t, uint8_t, uint64_t);
void can_tick(drive_app_t *, uint32_t, drive_sample_t);
}

static void compare(const drive_app_t &a, const drive_app_t &b)
{
    const auto &x = a.controller, &y = b.controller;
    assert(!std::memcmp(&x.config, &y.config, sizeof x.config));
    assert(!std::memcmp(x.steer_gain_knots, y.steer_gain_knots, sizeof x.steer_gain_knots));
    assert(a.drive_accel_ff_gain == b.drive_accel_ff_gain);
    assert(a.output.motor1_current == b.output.motor1_current);
    assert(a.output.motor2_current == b.output.motor2_current);
}

int main()
{
    float angles[]{60,300,180}, zero[3]{}, cmd[3]{};
    int16_t currents[6]{};
    auto *s = static_cast<Sim *>(v3_sim_create(angles,0,0,0,0,1,600));
    assert(s && v3_sim_arm_and_seed(s,0,front));
    assert(v3_sim_step_1ms(s,0,0,0,0,0,0,0,front,zero,zero,currents,cmd));
    for (auto &d : s->drive) {
        drive_app_t board, candidate;
        can_init(&board,d.io,d.id,d.session.node_boot);
        board.prepared = board.permitted = board.committed = true;
        board.last_ms = board.committed_ms = d.last_ms;
        board.active = d.active;
        can_tick(&board,d.last_ms,{front[d.id-1],0,0,true,true,true,{}});
        assert(board.permitted);
        compare(board,d);
        can_init_v2_tune(&board,d.io,d.id,d.session.node_boot);
        drive_init_v2_tune(&candidate,d.io,d.id,d.session.node_boot);
        compare(board,candidate);
    }
    v3_sim_destroy(s);
}
