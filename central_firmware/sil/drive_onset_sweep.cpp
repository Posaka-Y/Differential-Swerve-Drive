// Host comparison only. GNU ld wraps the PI call in this executable alone.
// No gain selection or compensation switch in the deployable drive.
#include "drive_plant.h"
#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <string_view>

namespace {
enum Change { P=1, I=2, Coulomb=4, Viscous=8, Boost=16 };
int changes;
constexpr double speed=.25*DSD_DRIVE_MODULE_RADIUS_M*60/(2*sil::pi*DSD_DRIVE_WHEEL_RADIUS_M);
}

extern "C" void __real_unit_controller_update(unit_controller_t*, const unit_measurement_t*,
                                               float, unit_control_output_t*);
extern "C" void __wrap_unit_controller_update(unit_controller_t *u, const unit_measurement_t *m,
                                               float dt, unit_control_output_t *out) {
    const float wheel=u->target.target_wheel_rpm;
    const float b=std::min(1.f,std::abs(wheel)/30);
    const float target=wheel/DSD_DRIVE_DRIVE_RATIO;
    auto &cfg=u->config;
    // The PI case now runs the deployed-source schedule untouched.
    // Reconstruct the R2 baseline for comparisons only.
    assert(std::abs(cfg.drive_mode_kp-(90-30*b))<.001f);
    assert(std::abs(cfg.drive_mode_ki-(100-50*b))<.001f);
    if (!(changes&P)) cfg.drive_mode_kp=30+30*b;
    if (!(changes&I)) cfg.drive_mode_ki=20+30*b;
    if (changes&Coulomb) u->drive_accel_ff_current+=450*target/(std::abs(target)+3);
    if (changes&Viscous) u->drive_accel_ff_current+=6*target;
    if (changes&Boost) {
        const float raw=(m->motor1_rpm-m->motor2_rpm)*.5f;
        const float v=u->drive_mode_filtered_rpm;
        const float measured=v+dt/(cfg.mode_rpm_filter_tau_s+dt)*(raw-v);
        if (std::abs(measured)<=cfg.drive_motion_threshold_rpm &&
            std::abs(target)>cfg.drive_motion_threshold_rpm) cfg.drive_mode_ki*=8;
    }
    __real_unit_controller_update(u,m,dt,out);
}

static void simulate(const char *name, int threshold, int direction) {
    const bool accel=std::string_view(name)!="R5";
    sil::DrivePlant plant;
    for (auto &m:plant.modules) m.stiction=threshold;
    assert(plant.prepare(0,1));
    dsd::central::ModuleTarget targets[3]{};
    const float steering_accel[3]{};
    int first=-1, quiet=0, settled=-1;
    double peak=0, minimum=1e6, restart=0, late=0, max_current=0;
    double begin=0;
    // Continue to hold even for would-be aborts, solely to compare residuals.
    for (int ms=0;ms<3200;ms++) {
        const int t=ms-300;
        if (ms%5==0) {
            const double end=t>=0 && t<800 ? std::min(speed,begin+1) : std::max(0.,begin-1);
            for (auto &m:targets) {
                m.steer_unwrapped_deg=90;
                m.wheel_rpm=direction*(accel ? begin : end);
                m.wheel_accel_rpm_per_s=accel ? direction*(end-begin)*200 : 0;
            }
            assert(plant.commit(ms,targets,steering_accel));
            begin=end;
        }
        assert(plant.tick(ms));
        const auto &d=plant.drive[0];
        const double rpm=direction*plant.wheels[0].rpm;
        const double sensed=direction*plant.state[0].wheel_rpm_milli*.001;
        assert(std::abs(d.controller.target.target_wheel_rpm)<=speed+.002);
        max_current=std::max(max_current,double(std::max(std::abs(d.output.motor1_current),
                                                        std::abs(d.output.motor2_current))));
        if (t>=0 && t<800) {
            if (first<0 && sensed>=5) first=t;
            peak=std::max(peak,rpm);
            if (t>=355 && t%5==0) minimum=std::min(minimum,sensed);
        }
        if (t>=895) {
            quiet=std::abs(rpm)<3 ? quiet+1 : 0;
            if (quiet>=100 && settled<0) settled=t-895;
            if (settled>=0) restart=std::max(restart,std::abs(rpm));
            if (t>=1895) late=std::max(late,std::abs(rpm));
        }
    }
    printf("%s,%d,%d,%d,%.3f,%.3f,%.0f,%d,%.3f,%.3f\n",name,threshold,direction,
           first,minimum,peak,max_current,settled,restart,late);
    assert(max_current<=plant.drive[0].controller.config.current_limit);
    assert(settled>=0 && late<5 && restart<5);
    if (threshold==420 && !changes) {
        if (accel) assert(minimum>=5 && peak<40);
        else assert(first>350 && minimum<5);
    }
}

// Keep the same boot and permission across both directions. No state reset
// at zero. Observe for two seconds after each stop, including failed starts.
static void asymmetric(const char *name, std::array<int,3> thresholds, int weak, int first) {
    sil::DrivePlant plant;
    constexpr double inertia[]={1.900,2.164,1.516};
    constexpr double damping[]={.345,.062,6.296};
    constexpr double rolling[]={171,175,213};
    for (int i=0;i<3;i++) {
        auto &m=plant.modules[i];
        m.inertia=inertia[i];
        m.damping=damping[i];
        m.rolling=rolling[i];
        m.stiction=thresholds[i];
        if (weak) m.shaft_gain[(weak<0)^(i==1)]=1.-std::abs(weak)*.01;
    }
    assert(plant.prepare(0,1));
    dsd::central::ModuleTarget targets[3]{};
    const float steering_accel[3]{};
    for (int pass=0;pass<2;pass++) {
        const int direction=pass ? -first : first;
        double begin=0, peak=0, min_rpm=1e6, steer=0, amps=0, late=0, restart=0;
        int first5=-1, quiet=0, settled=-1;
        bool tracking=true;
        double squared_error=0;
        int plateau_samples=0;
        for (int t=pass ? 0 : -300;t<2900;t++) {
            const int ms=300+pass*2900+t;
            if (t%5==0) {
                const double end=t>=0 && t<800 ? std::min(speed,begin+1) : std::max(0.,begin-1);
                for (auto &m:targets) {
                    m.steer_unwrapped_deg=90;
                    m.wheel_rpm=direction*begin;
                    m.wheel_accel_rpm_per_s=direction*(end-begin)*200;
                }
                assert(plant.commit(ms,targets,steering_accel));
                begin=end;
            }
            assert(plant.tick(ms));
            double fastest=0, slowest=1e6;
            for (int i=0;i<3;i++) {
                const auto &out=plant.drive[i].output;
                const double rpm=direction*plant.state[i].wheel_rpm_milli*.001;
                const double err=std::abs(plant.modules[i].steer_deg-90.);
                fastest=std::max(fastest,std::abs(plant.wheels[i].rpm));
                slowest=std::min(slowest,rpm);
                amps=std::max(amps,double(std::max(std::abs(out.motor1_current),std::abs(out.motor2_current))));
                steer=std::max(steer,err);
                if (t>=0 && t<800 && t%5==0) {
                    tracking &= rpm>=-5 && std::abs(rpm)<40 && err<=3;
                    if (t>=355) {
                        min_rpm=std::min(min_rpm,rpm);
                        squared_error+=(rpm-speed)*(rpm-speed);
                        ++plateau_samples;
                    }
                }
            }
            if (t>=0 && t<800 && first5<0 && slowest>=5) first5=t;
            peak=std::max(peak,fastest);
            if (t>=895) {
                quiet=fastest<3 ? quiet+1 : 0;
                if (quiet>=100 && settled<0) settled=t-895;
                if (settled>=0) restart=std::max(restart,fastest);
                if (t>=1895) late=std::max(late,fastest);
            }
        }
        assert(amps<=plant.drive[0].controller.config.current_limit && std::isfinite(peak));
        assert(plateau_samples==3*89);
        if (changes==(P|I)) {
            assert(tracking && min_rpm>=5);
            assert(settled>=0 && restart<5 && late<5);
        }
        std::printf("%s,%d,%d,%d,%d,%d,%d,%d,%d,%.3f,%.3f,%.3f,%.0f,%d,%.3f,%.3f,%.3f\n",
                    name,thresholds[0],thresholds[1],thresholds[2],weak,pass,direction,
                    tracking && min_rpm>=5,first5,min_rpm,peak,steer,amps,settled,restart,late,std::sqrt(squared_error/plateau_samples));
    }
}

int main(int argc,char **argv) {
    if (argc==2 && std::string_view(argv[1])=="--asymmetric") {
        puts("case,d1,d2,d3,weak_pct,pass,sign,tracking,first5_ms,min355_rpm,peak_rpm,steer_deg,peak_raw,quiet_ms,restart_rpm,late_rpm,rms_rpm");
        for (auto v : {std::pair<const char*,int>{"ramp",0},{"P",P},{"PI",P|I}}) {
            changes=v.second;
            std::array<int,3> loads{350,420,500};
            do {
                for (int weak : {0,-10,10,-20,20})
                    for (int sign : {-1,1}) asymmetric(v.first,loads,weak,sign);
            } while (std::next_permutation(loads.begin(),loads.end()));
        }
        return 0;
    }
    if (argc!=1) return 2;

    puts("case,threshold_raw,sign,first5_ms,min355_rpm,peak_rpm,peak_raw,quiet_ms,restart_rpm,late_rpm");
    for (auto variant : {std::pair<const char*,int>{"R5",0},{"ramp",0},{"P",P},{"I",I},
                         {"PI",P|I},{"coulomb",Coulomb},{"viscous",Viscous},{"boost",Boost},
                         {"dev16_terms",P|I|Coulomb|Viscous|Boost}}) {
        changes=variant.second;
        for (int s=350;s<=500;s+=10)
            for (int sign : {-1,1}) simulate(variant.first,s,sign);
    }
}
