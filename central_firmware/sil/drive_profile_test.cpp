// Use the actual V3 bridge including its per-tick FF override. No Isaac runtime.
#include "v3_isaac_bridge.cpp"
#include <cassert>
#include <cstring>
#include <cstdlib>

extern "C" {
void can_init(drive_app_t *, drive_io_t, uint8_t, uint64_t);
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

int main(int argc, char **argv)
{
    float angles[]{60,300,180}, zero[3]{}, cmd[3]{};
    int16_t currents[6]{};
    const float ff = argc==2 ? std::strtof(argv[1], nullptr) : 1;
    auto *s = static_cast<Sim *>(v3_sim_create(angles,0,0,0,0,ff,600));
    assert(s && v3_sim_arm_and_seed(s,0,front));
    drive_app_t board[3]{};
    for (auto &d : s->drive) {
        auto &a = board[d.id-1];
        can_init(&a,d.io,d.id,d.session.node_boot);
        a.prepared = a.permitted = a.committed = true;
        a.current.good_ms = a.last_ms = a.committed_ms = d.last_ms;
        a.active = d.active;
        can_tick(&a,d.last_ms,{front[d.id-1],0,0,true,true,true,{}});
        assert(a.permitted);
        compare(a,d);
    }
    // Same accepted reference and sensed state on both sides. Exercise
    // low-speed blend, high-speed PI and nonzero acceleration on all IDs.
    const float seg[]{60000,0,0,8,0,0,0,0,0,0,0,0};
    for (unsigned ms=0; ms<85; ++ms) {
        if (ms==20) assert(v3_sim_push_chunk(s,20000,1,40500,seg,1));
        assert(v3_sim_step_1ms(s,1000*ms,0,0,0,0,0,0,front,zero,zero,currents,cmd));
        for (const auto &d : s->drive) {
            auto &a = board[d.id-1];
            a.active = d.active;
            a.committed_ms = d.committed_ms;
            can_tick(&a,d.last_ms,{front[d.id-1],0,0,true,true,true,{}});
            assert(a.permitted);
            if (a.drive_accel_ff_gain != d.drive_accel_ff_gain) {
                std::fprintf(stderr,"drive %d wheel acceleration FF: CAN %g vs SIL %g (input %g)\n",
                             d.id,a.drive_accel_ff_gain,d.drive_accel_ff_gain,ff);
                v3_sim_destroy(s);
                return 1;
            }
            compare(a,d);
        }
    }
    assert(std::abs(cmd[0])>30);
    v3_sim_destroy(s);
}
