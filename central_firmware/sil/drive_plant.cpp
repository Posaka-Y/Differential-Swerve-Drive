#include "drive_plant.h"
#include <cmath>
#include <cstring>

namespace sil {
namespace {
constexpr double rotor_ratio=3591./187;
bool sent(void *ctx, uint16_t id, const void *data, uint8_t size) {
    auto &p=*static_cast<DrivePlant*>(ctx);
    if (id>V2_STATE && id<=V2_STATE+3 && size==sizeof(drive_v2_state_t))
        std::memcpy(&p.state[id-V2_STATE-1],data,size);
    if (id>V2_CURRENT && id<=V2_CURRENT+3 && size==sizeof(drive_v2_current_t))
        std::memcpy(&p.commands[id-V2_CURRENT-1],data,size);
    return true;
}
bool current(void*, int16_t, int16_t) { return true; }
int32_t milli(double x) { return std::lround(x*1000); }
}

drive_sample_t MotorPlant::sample(unsigned ms) {
    drive_sample_t m{};
    m.steer_deg=steer_deg;
    m.calibrated=m.amt_ok=m.motors_ok=true;
    m.rpm1=std::lround(history[ms%6][0]);
    m.rpm2=std::lround(history[ms%6][1]);
    for (int j=0;j<2;j++) {
        m.rotor_updated[j]=true;
        m.rotor[j]=std::lround(turns[j]*8192)&8191;
        history[ms%6][j]=(steer_mode+(j ? -drive_mode : drive_mode))*rotor_ratio;
    }
    return m;
}

void MotorPlant::advance(unsigned ms, int16_t m1, int16_t m2) {
    auto &delayed=effort[ms%2];
    const double common=delayed[0], diff=delayed[1];
    const double a=m1*shaft_gain[0], b=m2*shaft_gain[1];
    delayed[0]=(a+b)*.5;
    delayed[1]=(a-b)*.5;
    // Smooth steering friction, separate wheel breakaway and rolling friction.
    const double torque=common+steer_load;
    double steer=steer_mode+dt*(torque-1.14*steer_mode-343*std::tanh(steer_mode))/2.889;
    // A discrete integration step can cross zero without landing exactly on it.
    if (steer_breakaway>0 && std::abs(torque)<=steer_breakaway &&
        (steer_mode==0 || steer_mode*steer<0)) steer=0;
    double drive=drive_mode+dt*(diff-damping*drive_mode-std::copysign(rolling,drive_mode==0 ? diff : drive_mode))/inertia;
    if ((drive_mode==0 && std::abs(diff)<=stiction) ||
        (drive_mode*drive<0 && std::abs(diff)<=rolling)) drive=0;
    const double ds=(steer_mode+steer)*.5*dt, dw=(drive_mode+drive)*.5*dt;
    steer_deg+=ds*6*DSD_DRIVE_STEER_RATIO;
    turns[0]+=(ds+dw)*rotor_ratio/60;
    turns[1]+=(ds-dw)*rotor_ratio/60;
    steer_mode=steer;
    drive_mode=drive;
}

DrivePlant::DrivePlant() {
    for (int i=0;i<3;i++) {
        drive_init(&drive[i],{this,sent,current},i+1,i+10);
        wheels[i]={modules[i].steer_deg,0};
    }
}

bool DrivePlant::prepare(uint32_t ms,uint64_t epoch) {
    sequence=0;
    for (auto &d:drive) {
        drive_v2_request_t q{1,epoch,d.session.node_boot,1,0};
        drive_rx(&d,ms,V2_PREPARE+d.id,&q,sizeof q);
        if (!d.prepared || d.session.epoch!=epoch) return false;
    }
    return true;
}

bool DrivePlant::commit(uint32_t ms,const dsd::central::ModuleTarget targets[3],
                        const float acceleration[3]) {
    ++sequence;
    for (auto &d:drive) {
        const int i=d.id-1;
        const auto &m=targets[i];
        drive_v2_trajectory_t t{1,d.session.epoch,sequence,5000,0,0,0,0,0,0};
        t.steer_mdeg=milli(d.permitted ? m.steer_unwrapped_deg : modules[i].steer_deg);
        if (d.permitted) {
            t.steer_rate_mdeg_s=milli(m.steer_rate_deg_per_s);
            t.steer_accel_mdeg_s2=milli(acceleration[i]);
            t.wheel_rpm_milli=milli(m.wheel_rpm);
            t.wheel_accel_rpm_milli_s=milli(m.wheel_accel_rpm_per_s);
        }
        drive_rx(&d,ms,V2_TRAJECTORY+d.id,&t,sizeof t);
        if (!d.pending || d.staged.sequence!=sequence) return false;
    }
    drive_v2_commit_t c{1,drive[0].session.epoch,sequence,ms*1000};
    for (auto &d:drive) {
        drive_rx(&d,ms,V2_COMMIT,&c,sizeof c);
        if (!d.permitted) {
            auto q=d.session;
            q.flags=1;
            drive_rx(&d,ms,V2_PERMISSION+d.id,&q,sizeof q);
        }
        if (!d.permitted || d.active.sequence!=sequence) return false;
    }
    return true;
}

void DrivePlant::disable(uint32_t ms) {
    for (auto &d:drive) if (d.prepared || d.permitted) {
        auto q=d.session;
        q.flags=0;
        drive_rx(&d,ms,V2_PERMISSION+d.id,&q,sizeof q);
    }
}

bool DrivePlant::tick(uint32_t ms) {
    for (int i=0;i<3;i++) {
        auto &d=drive[i];
        auto &m=modules[i];
        drive_tick(&d,ms,m.sample(ms));
        if (d.errors) return false;
        m.advance(ms,d.output.motor1_current,d.output.motor2_current);
        wheels[i]={m.steer_deg,m.drive_mode*DSD_DRIVE_DRIVE_RATIO};
    }
    return true;
}
}
