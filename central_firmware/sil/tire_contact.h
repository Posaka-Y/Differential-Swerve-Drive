#pragma once
#include "rigid_body.h"
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace sil {
// Chassis-only mass and Izz from the 2026-11-28 USD, upper links excluded.
// Equal normal loads, centred COM, flat floor. Wheel speeds are prescribed by
// the identified servo response, so reflected motor inertia is not added again.
struct TireConfig {
    double mass=12.114279, izz=.473544, mu=.45;
    double relaxation_s=0; // optional lateral force build-up, before friction circle
    double longitudinal=6, lateral=6; // force / normal load per unit slip
    double low_speed=.30; // m/s, regularizes slip near rest
    double brake_scale=1; // sensitivity only, opposing the local travel direction
    double normal_ratio[3]={1,1,1}; // static reaction relative to equal share
    void validate() const {
        for (double x : {mass,izz,mu,longitudinal,lateral,low_speed,brake_scale})
            if (!std::isfinite(x) || x<=0) throw std::invalid_argument("invalid tire parameters");
        // Bound explicit integration at low speed for the installed module ring.
        double rate=9.81*std::max({longitudinal,longitudinal*brake_scale,lateral})/low_speed;
        double r=dsd::central::kProjectModuleRadiusM;
        if (rate*dt*std::max(1.,mass*r*r/izz) >= 1.)
            throw std::invalid_argument("contact too stiff for 1 ms");
    }
};

struct Chassis {
    double vx=0, vy=0, omega=0; // body axes
    double lateral_state[3]{};
    double max_slip=0;
    unsigned limited=0;
    void step(Pose &pose, const Wheels &wheels, const dsd::central::CoordinatorConfig &geometry,
              const TireConfig &cfg, double *traction=nullptr, double *slips=nullptr) {
        const double mean_normal=cfg.mass*9.81/3;
        double fx=0,fy=0,moment=0;
        for (int i=0;i<3;++i) {
            const double normal=mean_normal*cfg.normal_ratio[i];
            const auto &g=geometry.modules[i];
            const double angle=wheels[i].angle_deg/deg, c=std::cos(angle), s=std::sin(angle);
            const double x=vx-omega*g.y_m, y=vy+omega*g.x_m;
            const double along=c*x+s*y, across=c*y-s*x;
            const double rim=wheels[i].rpm*pi*g.wheel_radius_m/30;
            const double speed=std::max({cfg.low_speed,std::abs(along),std::abs(rim)});
            const double slip=rim-along;
            max_slip=std::max(max_slip,std::abs(slip));
            const double stiffness=cfg.longitudinal*(along*slip<0 ? cfg.brake_scale : 1.);
            const double u=stiffness*slip/speed;
            double v=-cfg.lateral*across/speed;
            if (cfg.relaxation_s>0) {
                lateral_state[i]+=dt/(dt+cfg.relaxation_s)*(v-lateral_state[i]);
                v=lateral_state[i];
            }
            const double demand=std::hypot(u,v);
            if (demand>cfg.mu) ++limited;
            const double scale=demand>cfg.mu ? normal*cfg.mu/demand : normal;
            if (traction) traction[i]=u*scale;
            if (slips) slips[i]=slip;
            const double xforce=(c*u-s*v)*scale, yforce=(s*u+c*v)*scale;
            fx+=xforce;
            fy+=yforce;
            moment+=g.x_m*yforce-g.y_m*xforce;
        }
        // Integrate in inertial axes expressed in the old body basis, then
        // rotate the velocity into the new body frame exactly once.
        const double x=vx+dt*fx/cfg.mass, y=vy+dt*fy/cfg.mass;
        const double next=omega+dt*moment/cfg.izz;
        const double turn=dt*(omega+next)*.5;
        const double c=std::cos(pose.yaw), s=std::sin(pose.yaw);
        pose.x+=dt*.5*(c*(vx+x)-s*(vy+y));
        pose.y+=dt*.5*(s*(vx+x)+c*(vy+y));
        pose.yaw+=turn;
        vx=std::cos(turn)*x+std::sin(turn)*y;
        vy=std::cos(turn)*y-std::sin(turn)*x;
        omega=next;
    }
};
}
