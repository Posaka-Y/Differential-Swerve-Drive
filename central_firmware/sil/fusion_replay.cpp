#include "control/central_fusion.h"
#include <cstdio>
#include <cstring>
#include <initializer_list>

using namespace dsd::central;
int main(int argc, char **argv)
{
    FusionConfig config;
    config.allow_degraded_override = true;
    const bool guarded = argc == 2 && !std::strcmp(argv[1],"--j4");
    if (argc != 1 && !guarded) return 1;
    CentralFusion shadow, bridge(guarded ? FusionConfig::j4_bridge() : config);
    FusionInput s{};
    s.odom_valid = s.imu_valid = true;
    unsigned long long stamp;
    while (std::scanf("%llu",&stamp) == 1) {
        s.time_us = stamp;
        if (std::scanf("%f%f%f%f%f%f%f",&s.j4,&s.j5,&s.j6,&s.accel[0],&s.accel[1],
                       &s.accel[2],&s.gz) != 7) return 1;
        unsigned running = 1, valid = 0;
        if (guarded && std::scanf("%f%f%f%u%u",&s.fk.vx_mps,&s.fk.vy_mps,
                                  &s.fk.omega_rad_per_s,&valid,&running) != 5) return 1;
        s.fk_valid = valid;
        const auto &raw = shadow.step(s);
        const auto &fused = bridge.step(s,running);
        if (guarded) {
            for (const auto *o : {&raw,&fused})
                std::printf("%u %.9g %.9g %.9g %.9g %.9g ",o->degraded_flags,o->pose.x,o->pose.y,
                            o->pose.yaw,o->twist.vy_mps,o->residuals[0]);
            std::puts("");
            continue;
        }
        std::printf("%u %u %.9g %.9g %.9g %.9g\n",raw.degraded_flags,fused.degraded_flags,
                    raw.pose.y,fused.pose.y,raw.residuals[0],raw.residuals[1]);
    }
    return std::feof(stdin) ? 0 : 1;
}
