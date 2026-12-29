#include "control/central_fusion.h"
#include <cstdio>

using namespace dsd::central;
int main()
{
    FusionConfig config;
    config.allow_degraded_override = true;
    CentralFusion shadow, bridge(config);
    FusionInput s{};
    s.odom_valid = s.imu_valid = true;
    unsigned long long stamp;
    while (std::scanf("%llu",&stamp) == 1) {
        s.time_us = stamp;
        if (std::scanf("%f%f%f%f%f%f%f",&s.j4,&s.j5,&s.j6,&s.accel[0],&s.accel[1],
                       &s.accel[2],&s.gz) != 7) return 1;
        const auto &raw = shadow.step(s);
        const auto &fused = bridge.step(s);
        std::printf("%u %u %.9g %.9g %.9g %.9g\n",raw.degraded_flags,fused.degraded_flags,
                    raw.pose.y,fused.pose.y,raw.residuals[0],raw.residuals[1]);
    }
    return std::feof(stdin) ? 0 : 1;
}
