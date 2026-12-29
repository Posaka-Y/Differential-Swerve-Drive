// Offline diagnostic only. No serial I/O, no changes to Drive R3.
#include "drive_plant.h"
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdio>

int main() {
    constexpr double goal=.25*DSD_DRIVE_MODULE_RADIUS_M*60/(2*sil::pi*DSD_DRIVE_WHEEL_RADIUS_M);
    puts("id3_stiction_raw,t_ms,id1_rpm,id2_rpm,id3_rpm,id3_cmd_sum_A,id3_peak_raw");
    for (int load=500;load<=950;load+=10) {
        sil::DrivePlant plant;
        plant.modules[2].stiction=load;
        plant.modules[2].inertia=1.516;
        plant.modules[2].rolling=213;
        plant.modules[2].damping=6.296;
        assert(plant.prepare(0,1));
        dsd::central::ModuleTarget m[3]{};
        float a[3]{};
        double begin=0;
        int peak=0;
        for(int ms=0;ms<=655;ms++) {
            const int t=ms-300;
            if(ms%5==0) {
                const double end=t<0 ? 0 : std::min(goal,begin+1);
                for(auto &w:m) {
                    w.steer_unwrapped_deg=90;
                    w.wheel_rpm=begin;
                    w.wheel_accel_rpm_per_s=(end-begin)*200;
                }
                assert(plant.commit(ms,m,a));
                begin=end;
            }
            assert(plant.tick(ms));
            const auto &out=plant.drive[2].output;
            const int u=std::abs(out.motor1_current)+std::abs(out.motor2_current);
            peak=std::max(peak,u/2);
            if(t>=0 && (t%20==0 || t==355))
                std::printf("%d,%d,%.3f,%.3f,%.3f,%.3f,%d\n",load,t,
                    plant.state[0].wheel_rpm_milli*.001,plant.state[1].wheel_rpm_milli*.001,
                    plant.state[2].wheel_rpm_milli*.001,u/819.2,peak);
        }
    }
}
