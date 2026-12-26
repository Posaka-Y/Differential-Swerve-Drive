// Paired B2 sensitivity trial. Only this executable opts into a wider hold-entry band.
#include "drive_plant.h"
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <string_view>

namespace {
void check_breakaway() {
    for (int sign : {-1,1}) {
        sil::MotorPlant m;
        m.steer_mode=sign*.01;
        m.steer_load=-sign*100;
        auto smooth=m;
        smooth.advance(0,0,0);
        assert(sign*smooth.steer_mode<0);  // legacy plant has no static threshold
        m.steer_breakaway=650;
        m.advance(0,0,0);
        assert(m.steer_mode==0);
        m.advance(1,0,0);
        assert(m.steer_mode==0);
        m.steer_load=-sign*651;
        m.advance(2,0,0);
        assert(sign*m.steer_mode<0);
    }
}

struct Result {
    int first5=-1;
    bool held=false;
    double peak_rpm=0, peak_i=0, peak_raw=0, residual=0, final_rpm=0;
};

Result run(bool candidate, double offset, int load, int threshold, int rpm, double kick=0) {
    sil::DrivePlant plant;
    auto &motor=plant.modules[0];
    motor.steer_deg=-60;
    motor.steer_breakaway=threshold;
    auto &unit=plant.drive[0];
    auto &u=unit.controller;
    assert(u.config.hold_enter_deg==.35f && u.config.hold_exit_deg==.70f &&
           u.config.hold_settle_ticks==180);
    if (candidate) u.config.hold_enter_deg=.50f;
    assert(plant.prepare(0,1));
    dsd::central::ModuleTarget target[3]{};
    target[0].steer_unwrapped_deg=-60;
    target[1].steer_unwrapped_deg=target[2].steer_unwrapped_deg=90;
    const float accel[3]{};
    Result r;
    constexpr int restart=5010;
    for (int ms=0;ms<restart+550;++ms) {
        // Arrival leaves a residual during the 180 ms settling window, before latching.
        if (ms==10) motor.steer_deg+=offset;
        if (kick && ms==1000) {
            assert(u.holding);
            motor.steer_deg=-60+kick;
        }
        motor.steer_load=(ms>=1200 && ms<1500) ? load : 0;
        if (ms%5==0) {
            // Same 200 rpm/s ramp and permission throughout the A/B restart.
            const int speed=std::clamp((ms-restart)/5,0,std::abs(rpm));
            target[0].wheel_rpm=std::copysign(speed,rpm);
            target[0].wheel_accel_rpm_per_s=ms>=restart && speed<std::abs(rpm)
                ? std::copysign(200,rpm) : 0;
            assert(plant.commit(ms,target,accel));
        }
        const double prev=std::abs(u.steer_mode_integral);
        assert(plant.tick(ms));
        const auto &o=unit.output;
        assert(std::isfinite(motor.steer_deg) && std::isfinite(plant.wheels[0].rpm));
        assert(std::abs(o.motor1_current)<=4000 && std::abs(o.motor2_current)<=4000);
        if (ms>=restart) {
            assert(!u.holding);
            if (ms>=restart+450) r.final_rpm+=std::copysign(1.,rpm)*plant.wheels[0].rpm/100;
            if (r.first5<0 && std::copysign(1.,rpm)*plant.state[0].wheel_rpm_milli>=5000)
                r.first5=ms-restart;
            continue;
        }
        if (ms==210) r.held=u.holding;
        if (kick && ms==1000) assert(!u.holding && o.steer_mode_target_rpm*kick<0);
        if (u.holding) {
            assert(std::abs(u.steer_mode_integral)<=prev);
            assert(o.steer_mode_target_rpm==0);
            // At rest no P or friction demand may hide behind a small net wheel torque.
            if (!o.steer_mode_measured_rpm)
                assert(std::abs(o.steer_mode_current-o.steer_mode_integral)<.001);
        }
        if (ms>=210) {
            r.peak_i=std::max(r.peak_i,double(std::abs(u.steer_mode_integral)));
            r.peak_raw=std::max(r.peak_raw,double(std::abs(o.steer_mode_current)));
            // Rotor common-mode speed (C620 shaft); distinct from wheel restart rpm.
            r.peak_rpm=std::max(r.peak_rpm,std::abs(motor.steer_mode)*3591/187);
        }
        if (ms==restart-1) r.residual=std::abs(motor.steer_deg+60);
    }
    assert(r.first5>=0 && r.residual<=.71);
    return r;
}
} // namespace

int main(int argc,char **argv) {
    if (argc!=2 || std::string_view(argv[1])!="--compare") return 2;
    check_breakaway();
    for (int speed : {15,30}) {
        int n=0, held[2]{}, turns[2]{}, added=0, worst_delay=-1000, lo=1000, hi=0;
        double peak_i[2]{}, peak_raw[2]{}, residual[2]{}, min_rpm=1000;
        for (double offset : {.146,-.293,.410,-.469,.234,-.381})
        for (int threshold : {650,850})
        for (int load : {-300,0,300})
        for (int sign : {-1,1}) {
            Result pair[2];
            for (int v=0;v<2;++v) {
                auto &r=pair[v];
                r=run(v,offset,load,threshold,sign*speed);
                held[v]+=r.held;
                turns[v]+=r.peak_rpm>=3;
                peak_i[v]=std::max(peak_i[v],r.peak_i);
                peak_raw[v]=std::max(peak_raw[v],r.peak_raw);
                residual[v]=std::max(residual[v],r.residual);
            }
            min_rpm=std::min(min_rpm,pair[1].final_rpm);
            added+=pair[0].peak_rpm<3 && pair[1].peak_rpm>=3;
            worst_delay=std::max(worst_delay,pair[1].first5-pair[0].first5);
            lo=std::min(lo,pair[1].first5);
            hi=std::max(hi,pair[1].first5);
            ++n;
        }
        std::printf("%d rpm n=%d held=%d/%d turns=%d/%d added=%d peak_I=%.2f/%.2f "
                    "peak_raw=%.2f/%.2f residual_deg=%.3f/%.3f first5_ms=%d..%d worst_delta_ms=%d min_final_rpm=%.2f\n",
                    speed,n,held[0],held[1],turns[0],turns[1],added,peak_i[0],peak_i[1],
                    peak_raw[0],peak_raw[1],residual[0],residual[1],lo,hi,worst_delay,min_rpm);
        assert(min_rpm>5);
        assert(held[1]==n && held[1]>held[0] && turns[0]>0 && turns[1]==0 && !added && worst_delay<=0);
        for (int sign : {-1,1}) {
            auto r=run(true,.234,0,650,sign*speed,sign*.85);
            assert(r.residual<.5);
            std::printf("kick=%+.2f deg residual=%.3f deg first5_ms=%d\n",sign*.85,r.residual,r.first5);
        }
    }
}
