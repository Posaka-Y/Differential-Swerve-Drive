#pragma once
#include "drive_plant.h"
#include "tire_contact.h"

namespace sil {
// Parameter units: raw/(mode rpm/s), raw, raw/(mode rpm). Effective load
// includes transmission losses. No fitted command-to-speed response here.
struct WheelLoad {
    DrivePlant p;
    Chassis body;
    TireConfig tire;
    dsd::central::CoordinatorConfig geometry;
    double gain, reflected, steer_inertia, steer_drag, steer_friction, imbalance;
    // Optional host-only sensitivity parameters. Zero leaves the original load intact.
    double play=0, slack[3]{}, toe[3]{}, radius_error[3]{}, volts=0, free_rpm=0;
    unsigned age;
    bool lifted;
    static constexpr double front[3]={-60,60,0}, polarity[3]={1,-1,-1};
    static constexpr double rotor=3591./187, radius_scale=1.02;
    static constexpr int columns=17;

    WheelLoad(dsd::central::CoordinatorConfig cfg, const double *q, const double *angle)
        : geometry(cfg), gain(q[0]), reflected(q[1]-q[2]), steer_inertia(q[5]),
          steer_drag(q[6]), steer_friction(q[7]), imbalance(q[9]), age(q[10]), lifted(!q[8]) {
        tire.mu=q[8];
        tire.low_speed=.65;
        for (int i=0;i<3;i++) {
            auto &m=p.modules[i];
            m.steer_deg=angle[i];
            m.inertia=q[2]*(1+(i-1)*imbalance);
            m.rolling=q[3]*(1+(i-1)*imbalance);
            m.stiction=std::max(m.rolling,420.);
            m.damping=q[4];
            p.drive[i].drive_accel_ff_gain=gain;
        }
    }

    bool start() {
        dsd::central::ModuleTarget zero[3]{};
        float acc[3]{};
        return p.prepare(0,1) && p.commit(0,zero,acc) && p.tick(0);
    }

    // Five local ticks per central command. Receive after tick 2, before tick 3.
    bool step(unsigned start_ms, const double *command, double *out) {
        for (unsigned k=0;k<5;k++) {
            unsigned ms=start_ms+k;
            // Schedule 2 alternates 4 and 6 ms spacing with the same mean age.
            unsigned phase=age==2 ? 2+(start_ms/5)%2 : 3;
            if (k==phase) {
                dsd::central::ModuleTarget target[3]{};
                float acc[3];
                for (int i=0;i<3;i++) {
                    const auto *x=command+5*i;
                    target[i].steer_unwrapped_deg=x[0];
                    target[i].steer_rate_deg_per_s=x[1];
                    acc[i]=x[2];
                    target[i].wheel_rpm=x[3];
                    target[i].wheel_accel_rpm_per_s=x[4];
                }
                if (!p.commit(ms-std::min(1u,age),target,acc)) return false;
            }
            Wheels w{};
            double load[3]{}, slip[3]{};
            for (int i=0;i<3;i++) {
                const auto &m=p.modules[i];
                w[i]={m.steer_deg-front[i]+toe[i],m.drive_mode*DSD_DRIVE_DRIVE_RATIO*polarity[i]*radius_scale*(1+radius_error[i])};
            }
            if (!lifted) body.step(p.pose,w,geometry,tire,load,slip);
            for (int i=0;i<3;i++,out+=columns) {
                auto &m=p.modules[i];
                auto &d=p.drive[i];
                auto sample=m.sample(ms);
                sample.steer_deg=std::round(m.steer_deg*4096/360)*360/4096;
                drive_tick(&d,ms,sample);
                if (!d.permitted || d.errors) return false;
                const auto &o=d.output;
                const auto &c=d.controller;
                auto &delayed=m.effort[0];
                const double a=delayed[0], b=delayed[1];
                auto available=[&](double demand, double speed) {
                    if (!free_rpm || speed*demand<=0) return demand;
                    // Linear back-EMF envelope, normalized to 24 V; no extra braking torque.
                    double limit=4000.*std::max(0.,volts/24.-std::abs(speed)/free_rpm);
                    return std::clamp(demand,-limit,limit);
                };
                delayed[0]=.5*(a+available(o.motor1_current,sample.rpm1));
                delayed[1]=.5*(b+available(o.motor2_current,sample.rpm2));
                const double row[columns]={command[i*5+3],command[i*5+4],
                    (sample.rpm1-sample.rpm2)*DSD_DRIVE_DRIVE_RATIO/(2*rotor),
                    command[i*5]-sample.steer_deg,
                    c.config.drive_mode_kp*(o.drive_mode_target_rpm-c.drive_mode_filtered_rpm),
                    o.drive_mode_integral,c.drive_accel_ff_current,double(o.motor1_current),
                    double(o.motor2_current),a,b,double(o.torque_scaling_active),slip[i],
                    double(c.holding),double(sample.rpm1),double(sample.rpm2),m.steer_deg};
                std::copy_n(row,columns,out);

                // In straight rolling, three equal tractive forces accelerate
                // the body. Reflect F/(mass/3) back to motor mode rpm/s.
                double rim=DSD_DRIVE_DRIVE_RATIO*geometry.modules[i].wheel_radius_m*pi/30*radius_scale;
                double reaction=polarity[i]*load[i]*3/tire.mass/rim*reflected;
                double effort=(a-b)*.5-reaction-m.damping*m.drive_mode;
                double free=m.drive_mode+dt*effort/m.inertia;
                double next=std::copysign(std::max(0.,std::abs(free)-dt*m.rolling/m.inertia),free);
                if (!m.drive_mode && std::abs(effort)<m.stiction) next=0;
                double steer=m.steer_mode+dt*((a+b)*.5-steer_drag*m.steer_mode-
                    steer_friction*std::tanh(m.steer_mode))/steer_inertia;
                double ds=(m.steer_mode+steer)*dt*.5, dw=(m.drive_mode+next)*dt*.5;
                const double travel=slack[i]+ds*6*DSD_DRIVE_STEER_RATIO;
                slack[i]=std::clamp(travel,-play,play);
                m.steer_deg+=travel-slack[i];
                m.turns[0]+=(ds+dw)*rotor/60;
                m.turns[1]+=(ds-dw)*rotor/60;
                m.steer_mode=steer;
                m.drive_mode=next;
            }
        }
        return true;
    }
};
} // namespace sil
