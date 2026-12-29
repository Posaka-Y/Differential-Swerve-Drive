#include "../tests/rt_test_rig.h"
#include "drive_plant.h"
#include <algorithm>
#include <cstdio>

constexpr float period = .005f;
constexpr float step = kMaxSteerDps * period;

// teleop-id2flip-20261221-230353. Reconstruct the D2 vectors from
// reported directions and a decaying speed envelope, not raw stick data.
// Hold moving feedback above flip lockout. Fill the three missing angles
// between 3819 and 3823 by interpolation. Speeds here are before projection.
static void near_icr()
{
    const auto cfg = default_coordinator_config();
    const auto &g = cfg.modules[1];
    ModuleFeedback fb[3]{};
    fb[1] = {-120, 45, true};
    CoordinatorState raw{}, limited{};
    float previous = -120;
    struct Sample { float deg, rpm; };
    const Sample samples[] = {
        {-120,40.2f}, {-125.37f,40.2f}, {-130.74f,40.2f}, {-136.10f,31.8f},
        {-141.47f,23.4f}, {-168.41f,14.9f}, {-222.17f,6.5f}, {-255.11f,3.f},
        {45,.1f}, {-90,0}
    };
    for (const auto &s : samples) {
        const float v = s.rpm * g.wheel_radius_m * 2*sil::pi / 60;
        const float a = s.deg / sil::deg;
        const Twist2d cmd{v*cosf(a)+g.y_m, v*sinf(a)-g.x_m, 1};
        CoordinatorOutput old{}, out{};
        assert(coordinate_twist(cfg,cmd,{},fb,&raw,&old));
        assert(coordinate_twist(cfg,cmd,{},fb,&limited,&out,period));
        const auto &m = out.modules[1];
        if (v > cfg.zero_speed_epsilon_mps) assert(fabsf(old.modules[1].steer_unwrapped_deg-s.deg)<.001f);
        if (s.deg == -255.11f) {
            assert(fabsf(old.modules[1].steer_unwrapped_deg+123)>120);
            assert(m.wheel_rpm==0 && m.steer_rate_deg_per_s==-kMaxSteerDps);
        }
        assert(fabsf(m.steer_unwrapped_deg-previous)<=step+.0001f);
        if (v <= cfg.zero_speed_epsilon_mps) {
            assert(m.held_at_zero_speed && m.steer_unwrapped_deg==previous &&
                   !m.steer_rate_deg_per_s && !m.wheel_rpm);
        }
        previous = m.steer_unwrapped_deg;
        fb[1].steer_unwrapped_deg = -123;
    }
}

int main()
{
    near_icr();
    Rig rig;
    sil::DrivePlant plant;
    for (auto &m : plant.modules) m.steer_deg = 12;
    rig.ready();
    assert(plant.prepare(0,rig.epoch));
    rig.mode(RUN_TELEOP);
    const auto &hold = rig.tick(State::Ready);
    assert(plant.commit(0,hold.allocation.modules,hold.steer_accel_dps2));
    float previous[3]{12,12,12};
    float peak = 0, max_step = 0;
    bool crossed = false;
    // At omega=2, vx=-0.5 cancels D2 translation exactly. Sweep across
    // with and without a lateral offset, then reverse both stick axes.
    const Twist2d sticks[] = {{1,0,0},{-1,0,0},{0,1,0},{0,-1,0},
        {0,0,2},{-1,0,2},{0,.003f,2},{-1,.003f,2},{1,0,-2},{0,1,0}};
    unsigned ms = 0;
    for (auto stick : sticks) {
        for (int t=0; t<500; ++t,++ms) {
            if (ms && ms%5==0) {
                for (int i=0;i<3;i++)
                    rig.in.wheels[i] = {float(plant.wheels[i].angle_deg),float(plant.wheels[i].rpm),true};
                TeleopInput input{uint32_t(rig.seq+1),0,Connected|R1,
                                  stick.vx_mps,stick.vy_mps,stick.omega_rad_per_s};
                assert(rig.send(TELEOP_INPUT,&input,sizeof input));
                const auto &o = rig.tick(State::Running);
                for (int i=0;i<3;i++) {
                    const auto &m = o.allocation.modules[i];
                    max_step = std::max(max_step,fabsf(m.steer_unwrapped_deg-previous[i]));
                    assert(max_step <= step+.0001f);
                    assert(fabsf(m.steer_rate_deg_per_s)<=kMaxSteerDps);
                    previous[i] = m.steer_unwrapped_deg;
                    if (i==1 && m.held_at_zero_speed && o.command.omega_rad_per_s==2) crossed=true;
                }
                assert(plant.commit(ms,o.allocation.modules,o.steer_accel_dps2));
            }
            assert(plant.tick(ms));
            for (int i=0;i<3;i++)
                peak = std::max(peak,fabsf(previous[i]-float(plant.wheels[i].angle_deg)));
        }
    }
    assert(crossed && max_step>2.69f && peak<120);
    printf("5 ms peak step %.4f deg, peak tracking error %.3f deg\n",max_step,peak);
}
