// Compile separately against the pinned V2 PI and the canonical V3 drive.
// Inputs: identified loads and 1 ms reference rows, optionally with measured angle.
#ifdef REVIEW_V2
extern "C" {
#include "control/drive_rc.h"
}
#else
#include "drive_v3_app.h"
#endif
#include <cassert>
#include <cmath>
#include <algorithm>
#include <cstdio>

struct Sample { float angle; int16_t a,b; };

int main() {
    int n,delay,bits,variant;
    double js,fs,bs,ts,jd,fd,bd,td,cross;
    while(std::scanf("%d%d%d%d%lf%lf%lf%lf%lf%lf%lf%lf%lf",&n,&delay,&bits,&variant,
                     &js,&fs,&bs,&ts,&jd,&fd,&bd,&td,&cross)==13) {
        assert(std::abs(delay)<20);
#ifdef REVIEW_V2
        drive_closed_t d{};
        drive_rc_configure(&d);
        if(variant==1) {
            d.controller.config.drive_coulomb_ff_current=0;
            d.controller.config.drive_viscous_ff_current_per_mode_rpm=0;
        }
#else
        drive_app_t d{};
        drive_init(&d,{nullptr,[](void*,uint16_t,const void*,uint8_t){return true;},
                       [](void*,int16_t,int16_t){return true;}},1,1);
        if(variant==1) d.controller.config.mode_integral_limit=1200;
        if(variant==2) { // Restore only the outer gains.
            d.controller.config.angle_kp_rpm_per_deg=4;
            d.controller.config.moving_angle_kp_rpm_per_deg=1;
        }
        if(variant==3) { // Restore only the inner P / brake schedule.
            for(auto &k:d.controller.steer_gain_knots) {
                k.mode_kp=120;
                k.brake_kp_multiplier=1;
            }
        }
        if(variant==4) {
            for(auto &k:d.controller.steer_gain_knots) k.accel_ff_gain=k.decel_ff_gain=.5f;
        }
        d.prepared=d.permitted=d.committed=true;
#endif
        Sample buf[32]{};
        double s=0,w=0,a=0,is=0,iw=0,sq=0,peak=0,lo=1e6,hi=-1e6,integ=0,wq=0;
        int sat=0,count=0,stop=0;
        for(int i=0;i<n;++i) {
            double ref,rate,acc,rpm,slope,truth;
            assert(std::scanf("%lf%lf%lf%lf%lf%lf",&ref,&rate,&acc,&rpm,&slope,&truth)==6);
            if(stop) continue;
            if(!i) a=ref;
            double q=360./(1<<bits);
            buf[i%32]={float(std::round(a/q)*q),int16_t(std::lround((s+w)*19)),int16_t(std::lround((s-w)*19))};
            // Negative delay selects periodic dropped frames, not a sensor offset.
            int age=delay<0 ? i%(1-delay) : delay;
            auto m=buf[std::max(0,i-age)%32];
            // Only the rotor sample ages. AMT22 is read every tick.
            m.angle=buf[i%32].angle;
#ifdef REVIEW_V2
            auto &c=d.controller;
            float blend=std::min(1.,std::abs(rpm)/30);
            c.config.drive_mode_kp=90-30*blend;
            c.config.drive_mode_ki=100-50*blend;
            unit_measurement_t measured{m.angle,m.a/19.f,m.b/19.f};
            unit_controller_set_target(&c,rpm,ref);
            unit_controller_set_steer_rate_ff_rpm(&c,rate/6);
            unit_controller_set_steer_accel_ff_rpm_per_s(&c,acc/6);
            unit_controller_update(&c,&measured,.001f,&d.output);
#else
            if(i%5==0) {
                auto &r=d.active;
                r.steer_mdeg=std::lround(ref*1000);
                r.steer_rate_mdeg_s=std::lround(rate*1000);
                r.steer_accel_mdeg_s2=std::lround(acc*1000);
                r.wheel_rpm_milli=std::lround(rpm*1000);
                r.wheel_accel_rpm_milli_s=std::lround(slope*1000);
                d.committed_ms=i;
            }
            drive_tick(&d,i,{m.angle,m.a,m.b,true,true,true,{}});
            if(!d.permitted) {
                const auto &r=d.active;
                float t=(i%5)*.001f;
                float target=.001f*(r.steer_mdeg+t*(r.steer_rate_mdeg_s+.5f*t*r.steer_accel_mdeg_s2));
                assert(d.errors==1 && std::abs(target-m.angle)>120);
                assert(!d.output.motor1_current && !d.output.motor2_current);
                peak=std::max(peak,double(std::abs(target-m.angle)));
                stop=i+1;
                continue;
            }
#endif
            if(std::isfinite(truth)) {
                auto error=std::abs(truth-a);
                sq+=error*error;
                peak=std::max(peak,error);
                ++count;
            }
            if(i>=n-500) {lo=std::min(lo,a);hi=std::max(hi,a);}
            wq+=std::pow(rpm-w*32/11,2);
            auto &o=d.output;
            sat+=o.torque_scaling_active;
            integ=std::max(integ,double(std::abs(d.controller.steer_mode_integral)));
            assert(std::max(std::abs(o.motor1_current),std::abs(o.motor2_current))<=4000);
            // Same uncoupled loads + cross inertia as sil/swerve_plant.cpp.
            is+=(.5*(o.motor1_current+o.motor2_current)-is)/ts;
            iw+=(.5*(o.motor1_current-o.motor2_current)-iw)/td;
            double ds=(is-bs*s-fs*std::tanh(s))/js;
            double dw=(iw-bd*w-fd*std::tanh(w)-cross*ds)/jd;
            a+=(s+.0005*ds)*6*8/11*.001;
            s+=.001*ds;
            w+=.001*dw;
        }
        std::printf("%d %.6f %.6f %d %.6f %.6f %.6f %d\n",count,std::sqrt(sq/count),peak,sat,
                    stop ? NAN : hi-lo,integ,std::sqrt(wq/(stop ? stop-1 : n)),stop);
    }
}
