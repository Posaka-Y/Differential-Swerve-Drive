// CPU-only controller-in-loop test. Model from float_steer_sil.c (lifted).
#include "drive_v3_app.h"
#include <algorithm>
#include <cassert>
#include <cmath>
#include <iostream>
#include <random>
#include <string>
using std::abs;

constexpr double sr=8./11, wr=32./11, dt=.001, pi=3.141592653589793;
struct Fit {
    double js, fs, bs, ts, drag, cross, jd, fp, fn, bd, td, stiction;
};
struct Reference { double theta, rate, accel, wheel, slope; };

Reference path(int route, double t) {
    // Launch, then simultaneous steering and wheel reversal, then stop.
    double r=route==1 ? -1 : 1;
    if (t<.6) return {0,0,0,r*std::min(20.,100*t),t<.2 ? r*100 : 0};
    if (route==3) {
        // Held-out smooth excursion. Steering position, rate and acceleration
        // join the hold continuously. Wheel velocity and slope do likewise.
        double q=pi/1.8, x=q*(t-.6);
        if (t<2.4) {
            double h=sin(x), c=cos(x);
            return {70*pow(h,4),280*q*h*h*h*c,280*q*q*(3*h*h*c*c-pow(h,4)),
                    20+240*pow(h,3)*c,240*q*(3*h*h*c*c-pow(h,4))};
        }
        return {0,0,0,std::max(0.,20-100*(t-2.4)),t<2.6 ? -100. : 0.};
    }
    double period=route==0 ? 1.5 : route==1 ? 1.2 : .8;
    double amp=route==0 ? 32 : route==1 ? 40 : 55;
    double q=2*pi/period, x=q*(t-.6);
    if (t<.6+2*period) {
        double peak=route==2 ? 610 : 160;
        return {r*amp*(1-cos(x)),r*amp*q*sin(x),r*amp*q*q*cos(x),
                r*(20+peak*sin(x)),r*peak*q*cos(x)};
    }
    double end=t-.6-2*period;
    return {0,0,0,r*std::max(0.,20-100*end),end<.2 ? -r*100 : 0};
}

int milli(double x) { return std::lround(1000*x); }

// Test-only linker seam. Inject before the production PI and common limiter.
static double extra;
extern "C" void __real_unit_controller_update(unit_controller_t*,const unit_measurement_t*,
                                               float,unit_control_output_t*);
extern "C" void __wrap_unit_controller_update(unit_controller_t *u,const unit_measurement_t *m,
                                               float dt_s,unit_control_output_t *out) {
    u->drive_accel_ff_current+=float(extra);
    __real_unit_controller_update(u,m,dt_s,out);
}

void run(const std::string &name, int id, Fit p, int route, int seed,
         double mass, double mu, int delay, bool drop, double coupling) {
    drive_app_t a{};
    drive_io_t io{nullptr, [](void*,uint16_t,const void*,uint8_t){return true;},
                  [](void*,int16_t,int16_t){return true;}};
    bool steerOnly=name=="steer" || name=="fixed" || name=="cross" || name=="dob";
    bool retry=name=="boost" || name=="shape";
    if (name=="V3" || name=="hold4" || retry) drive_init(&a,io,id,1);
    else drive_init_v2_tune(&a,io,id,1);
    auto &cfg=a.controller.config;
    if (retry) cfg.drive_stuck_ki_multiplier=8;
    if (steerOnly || name=="noFF")
        cfg.drive_coulomb_ff_current=cfg.drive_viscous_ff_current_per_mode_rpm=0;
    if (steerOnly || name=="noBoost") cfg.drive_stuck_ki_multiplier=0;
    if (steerOnly) cfg.drive_integral_floor_current=200;
    if (name=="wheel") {
        drive_app_t base{};
        drive_init(&base,io,id,1);
        auto &c=base.controller.config;
        c.drive_mode_integral_limit=cfg.drive_mode_integral_limit;
        c.drive_integral_floor_current=cfg.drive_integral_floor_current;
        c.drive_coulomb_ff_current=cfg.drive_coulomb_ff_current;
        c.drive_coulomb_ff_softsign_mode_rpm=cfg.drive_coulomb_ff_softsign_mode_rpm;
        c.drive_viscous_ff_current_per_mode_rpm=cfg.drive_viscous_ff_current_per_mode_rpm;
        c.drive_stuck_ki_multiplier=cfg.drive_stuck_ki_multiplier;
        a=base;
    }
    if (name=="fixed" || name=="hold4") cfg.moving_angle_kp_rpm_per_deg=cfg.angle_kp_rpm_per_deg;
    double estimate=0,prevS=0,prevD=0,filtered=0;
    extra=0;
    // Inject accepted intervals after handshake. Keep real guards and control.
    a.permitted=a.prepared=a.committed=true;
    drive_sample_t m{0,0,0,true,true,true,{}};
    drive_tick(&a,0,m);
    std::mt19937 rng(seed);
    double s=0,d=0,is=0,iw=0,angle=0,sq=0,wq=0,peak=0;
    int sat=0,start=600,consecutive=0;
    drive_sample_t samples[32]{};
    int n=route==0 ? 4200 : route==1 ? 3600 : 2800;
    int completed=n;
    for (int k=0;k<n;++k) {
        auto r=path(route,k*dt);
        if (k%5==0) {
            a.committed_ms=k+1;
            a.active.steer_mdeg=milli(r.theta);
            a.active.steer_rate_mdeg_s=milli(r.rate);
            a.active.steer_accel_mdeg_s2=milli(r.accel);
            a.active.wheel_rpm_milli=milli(r.wheel);
            a.active.wheel_accel_rpm_milli_s=milli(r.slope);
        }
        auto &obs=samples[k%32];
        obs={float(round(angle*4096/360)*360/4096),int16_t(round((s+d)*19)),
             int16_t(round((s-d)*19)),true,true,true,{}};
        m=samples[std::max(k-delay,0)%32];
        if (drop && k && rng()%100<5) {
            m.rpm1=samples[std::max(k-delay-1,0)%32].rpm1;
            m.rpm2=samples[std::max(k-delay-1,0)%32].rpm2;
        }
        if (name=="shape") {
            // At 5 rpm of additional feedback, the former 4 -> 1 blend
            // is fully engaged. Bound the extra correction to that budget.
            double t=(k%5)*dt;
            double ref=.001*(a.active.steer_mdeg+t*(a.active.steer_rate_mdeg_s+
                                               .5*t*a.active.steer_accel_mdeg_s2));
            cfg.moving_angle_kp_rpm_per_deg=1+3/(1+.6*abs(ref-m.steer_deg));
        }
        if (name=="cross")
            extra=p.cross*a.active.steer_accel_mdeg_s2/(6000*sr);
        if (name=="dob") {
            // No access to plant state. Filter the last applied, rounded input.
            double cs=(m.rpm1+m.rpm2)/38., cd=(m.rpm1-m.rpm2)/38.;
            filtered+=(.5*(a.output.motor1_current-a.output.motor2_current)-filtered)/p.td;
            double residual=filtered-(p.jd*(cd-prevD)+p.cross*(cs-prevS))/dt;
            bool on=abs(cd)>5 && !a.controller.combined_saturated;
            estimate=on ? std::clamp(estimate+(residual-estimate)/51.,-500.,500.) : 0;
            extra=estimate;
            prevS=cs;
            prevD=cd;
        }
        drive_tick(&a,k+1,m);
        if (!a.permitted) {
            // Stop on the original guard, never extend a failed path.
            assert(!a.output.motor1_current && !a.output.motor2_current);
            peak=std::max(peak,abs(r.theta-angle));
            completed=k;
            break;
        }
        auto &o=a.output;
        assert(std::max(abs(o.motor1_current),abs(o.motor2_current))<=4000);
        assert(abs(o.steer_mode_current)+abs(o.drive_mode_current)<=4000.01);
        sat+=o.torque_scaling_active;
        sq+=pow(r.theta-angle,2);
        wq+=pow(r.wheel-d*wr,2);
        peak=std::max(peak,abs(r.theta-angle));
        consecutive=(route==1 ? -d : d)*wr>=5 ? consecutive+1 : 0;
        if (k<600 && consecutive==20) start=std::min(start,k-19);
        is+=(.5*(o.motor1_current+o.motor2_current)-is)/p.ts;
        iw+=(.5*(o.motor1_current-o.motor2_current)-iw)/p.td;
        double spin=std::min(1.,abs(s)/std::max(1.,abs(d)));
        double as=(is-mu*(p.fs*tanh(s)+p.bs*s))/(mass*p.js);
        double load=iw-mu*(p.drag*tanh(s)*spin+p.bd*d)-mass*coupling*p.cross*as;
        double f=mu*(d>=0 ? p.fp : p.fn)*(1-spin);
        double next=d+dt*(load-f*tanh(d/.3))/(mass*p.jd);
        if ((abs(d)<.12 || d*next<0) && abs(load)<mu*p.stiction*(1-spin)) next=0;
        d=next;
        s+=dt*as;
        angle+=6*dt*sr*s;
    }
    // Independent missing feedback injection. No restart on a fresh sample.
    m.motors_ok=false;
    drive_tick(&a,completed+1,m);
    m.motors_ok=true;
    drive_tick(&a,completed+2,m);
    assert(!a.permitted && !a.output.motor1_current && !a.output.motor2_current);
    std::cout<<name<<' '<<id<<' '<<route<<' '<<seed<<' '<<mass<<' '<<mu<<' '
             <<delay<<' '<<drop<<' '<<coupling<<' '<<sqrt(sq/completed)<<' '<<peak<<' '
             <<sqrt(wq/completed)<<' '<<start<<' '<<sat<<' '<<(completed<n ? completed : 0)<<'\n';
}

int main() {
    int id,route,seed,delay,drop;
    Fit p;
    std::string name;
    double mass,mu,coupling;
    while (std::cin>>name>>id>>p.js>>p.fs>>p.bs>>p.ts>>p.drag>>p.cross
           >>p.jd>>p.fp>>p.fn>>p.bd>>p.td>>p.stiction
           >>route>>seed>>mass>>mu>>delay>>drop>>coupling)
        run(name,id,p,route,seed,mass,mu,delay,drop,coupling);
}
