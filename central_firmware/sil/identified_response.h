#pragma once
#include "rigid_body.h"
#include <array>
#include <cmath>
#include <stdexcept>

namespace sil {
// Discrete command -> measured response. Replaces the entire local servo
// and its load in this bench; do not cascade it with the motor simulation.
struct ResponseAxis {
    static constexpr double period = .005;
    std::array<double, 42> history{};
    unsigned head=0, delay=0;
    double fraction=0, ff=0, pole=0, second=0, y=0, z=0;

    void reset(double initial, const double *p) {
        const auto tau=p[0], lag=p[1], lead=p[2], tau2=p[3];
        if (!(tau>=.001 && tau<=.4 && lag>=period && lag<=.2 &&
              lead>=0 && lead<=.25 && tau2>=0 && tau2<=.25))
            throw std::invalid_argument("invalid response parameters");
        history.fill(initial);
        head=0;
        y=z=initial;
        delay=unsigned(lag/period);
        fraction=lag/period-delay;
        ff=lead;
        pole=std::exp(-period/tau);
        second=tau2>0 ? std::exp(-period/tau2) : 0;
    }

    // Called at tick k to predict the observation at tick k+1.
    double next(double target, double rate) {
        history[head]=target+ff*rate;
        const unsigned n=history.size();
        head=(head+1)%n;
        const double a=history[(head+n-delay)%n], b=history[(head+n-delay-1)%n];
        y=pole*y+(1-pole)*(a+fraction*(b-a));
        z=second*z+(1-second)*y;
        return z;
    }
};

struct IdentifiedResponse {
    ResponseAxis rpm[3], angle[3];
    Wheels previous{}, next{};

    void reset(const Wheels &wheels, const double *parameters) {
        for (int i=0;i<3;++i) {
            rpm[i].reset(wheels[i].rpm,parameters+8*i);
            angle[i].reset(wheels[i].angle_deg,parameters+8*i+4);
        }
    }
    void command(const Wheels &wheels, const dsd::central::ModuleTarget *m) {
        for (int i=0;i<3;++i) {
            previous[i]=wheels[i];
            next[i]={angle[i].next(m[i].steer_unwrapped_deg,m[i].steer_rate_deg_per_s),
                     rpm[i].next(m[i].wheel_rpm,m[i].wheel_accel_rpm_per_s)};
        }
    }
    void sample(unsigned ms, Wheels &wheels) const {
        const double f=(ms%5+1)/5.;
        for (int i=0;i<3;++i) {
            const auto &a=previous[i], &b=next[i];
            wheels[i]={a.angle_deg+f*(b.angle_deg-a.angle_deg),a.rpm+f*(b.rpm-a.rpm)};
        }
    }
};
}
