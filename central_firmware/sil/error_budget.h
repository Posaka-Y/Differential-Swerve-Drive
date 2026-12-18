#pragma once
#include "swerve_plant.h"
#include <iosfwd>

namespace sil {
struct Metric {
    double squares = 0, peak = 0;
    int count = 0;
    void add(double value);
    double rms() const;
};

struct Budget {
    Metric timing, estimation, allocation, tracking, total, heading, steer, wheel;
    void score(Pose ideal, Pose delayed, Pose expected, Pose commanded, Pose actual, Pose estimate,
               const Wheels &targets, const Wheels &measured);
    void print(std::ostream &out, const char *scenario, const char *controller, bool json) const;
};
}  // namespace sil
