// CPU bench. Build the same source against baseline and candidate. Real
// host-bin/3, CAN1, CAN3, control and PI. FK of independent lifted axes.
#include "central_v3_app.h"
#include "lifted_axis.h"
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <random>
using namespace dsd::central;
using namespace dsd::host;
namespace {
constexpr int start=1200, end=3200;
struct Point {double x=0,y=0,yaw=0;};
struct Result {double stop=0, error=0, steer=0, wheel=0, distance=0, skew=0;};
struct Bench {
    CentralApp *app{};
    drive_app_t drives[3]{};
    Axis axis[3]{};
    Frame frame{};
    std::mt19937 rng;
    int ms=0, scenario=0, width=0;
    bool coil=false;
    float probability=0;
    bool drop(int path) {
        if (ms<start || ms>=end) return false;
        return scenario==0 ? rng() < probability*4294967296. : scenario==path && ms<start+width;
    }
};
Bench *b;
size_t read_usb(uint8_t *data,size_t cap) {
    auto &f=b->frame;
    size_t n=f.size;
    assert(n<=cap);
    memcpy(data,f.bytes,n);
    f.size=0;
    return n;
}
template<class T> void send(Type type,T obj) {
    assert(encode(type,b->ms,&obj,sizeof obj,b->frame));
    b->app->poll_host(b->ms*1000);
}
bool tx(uint16_t id,const void *p,uint8_t n) {
    const int ms=b->ms;
    // Counterfactual only: U1 extrapolates its previous slope for each
    // missing segment. Successful local application prevents group braking.
    // Use no fields of the missing command, including its sequence.
    if (id==V2_TRAJECTORY+1 && b->scenario==10 && b->drop(10)) {
        auto &d=b->drives[0];
        auto predicted=d.active;
        ++predicted.sequence;
        predicted.steer_mdeg+=std::lround(.005*predicted.steer_rate_mdeg_s);
        predicted.wheel_rpm_milli+=std::lround(.005*predicted.wheel_accel_rpm_milli_s);
        drive_rx(&d,ms,id,&predicted,sizeof predicted);
        return true;
    }
    if (id==V2_TRAJECTORY+1 && b->scenario==7 && ms==start) return false;
    if (id==V2_TRAJECTORY+1 && b->scenario==6 && ms==start) return true;
    if ((id>V2_TRAJECTORY && id<=V2_TRAJECTORY+3 && b->drop(id==V2_TRAJECTORY+1?1:9)) ||
        (id==V2_COMMIT && b->drop(2))) return true;
    for (auto &d:b->drives) {
        drive_rx(&d,ms,id,p,n);
        if (b->scenario==5 && ms==start) drive_rx(&d,ms,id,p,n);
        if (b->scenario==6 && ms==start && id==V2_COMMIT && d.id==1) {
            drive_v2_trajectory_t late=d.active;
            ++late.sequence;
            drive_rx(&d,ms,V2_TRAJECTORY+1,&late,sizeof late);
            drive_rx(&d,ms,id,p,n);
        }
    }
    return true;
}
bool reply(void *,uint16_t id,const void *p,uint8_t n) {
    if (!b->drop(8)) b->app->can3_rx(b->ms*1000,id,p,n);
    return true;
}
void odom() {
    for (int id:{CAN1_ODOM_XY,CAN1_ODOM_YAW,CAN1_IMU_COMPACT,CAN1_ODOM_WHEELS}) {
        uint8_t wire[8]{};
        if(id==CAN1_ODOM_YAW || id==CAN1_ODOM_WHEELS) {
            wire[id==CAN1_ODOM_YAW?6:7]=b->ms/10;
            wire[id==CAN1_ODOM_YAW?7:6]=13;
        }
        if (!b->drop(3)) b->app->can1_rx(1000*b->ms,id,wire,8);
    }
}
Point baseline[end];
Result run(double speed,int seed,int path,int width,double prob,bool stress=false,bool pulse=false) {
    Bench bench;
    b=&bench;
    b->scenario=path; b->width=width; b->probability=prob; b->rng.seed(seed);
    CentralApp central(10,{read_usb,[](const uint8_t*,size_t){return true;},
        [](uint16_t,const uint8_t*){return true;},tx,[]{return true;},[](bool v){b->coil=v;}});
    b->app=&central;
    for(int i=0;i<3;++i)
        drive_init(&b->drives[i],{nullptr,reply,[](void*,int16_t,int16_t){return true;}},i+1,i+1);
    Point q;
    Result r;
    double prev[3][5][2]{};
    const auto g=default_coordinator_config();
    drive_sample_t buffer[3][5]{};
    for(int &t=b->ms;t<end;++t) {
        if (t==0) send(HELLO,Hello{});
        if (t%10==0) odom();
        if (t%20==0 && !b->drop(4)) {
            double a=(seed%2?1:-1)*.36*std::sin(3*std::max(0,t-900)*.001);
            bool run=t>=100;
            // Held-out challenge: end a brake request at the lost frame.
            double demand=speed-(pulse && t==start-20 ? .12 : 0.);
            send(TELEOP_INPUT,TeleopInput{unsigned(t/20+1),0,uint16_t(Connected|R1|(run?0:Neutral)),
                      run?float(demand*cos(a)):0.f,run?float(demand*sin(a)):0.f,0});
        }
        if (t==25 || t==70) send(MODE_REQ,ModeReq{uint8_t(t==25?ARM:RUN_TELEOP),unsigned(t)});
        if (t%5==0) {
            auto state=central.tick(t*1000).op.state;
            if (t==start-5) assert(state==OperationState::Running);
            if (t>=start && state!=OperationState::Running) r.stop=1;
        }
        double vx=0,vy=0,omega=0,lo=1e9,hi=-1e9;
        for(int i=0;i<3;i++) {
            auto &axis=b->axis[i];
            auto &d=b->drives[i];
            auto m=axis.sample();
            buffer[i][t%5]=m;
            if(stress && t>=4) {
                auto delayed=buffer[i][(t+1)%5];
                m.rpm1=delayed.rpm1; m.rpm2=delayed.rpm2;
            }
            drive_tick(&d,t,m);
            axis.advance(i,d.output,stress&&i==0?1.3:1,stress&&i==0?1.5:1);
            const auto &ref=d.controller.target;
            auto &prior=prev[i][t%5];
            if (t>=start && !r.stop && d.permitted) {
                r.steer=std::max(r.steer,std::abs(std::remainder(ref.target_steer_deg-prior[0],360.)));
                r.wheel=std::max(r.wheel,std::abs(ref.target_wheel_rpm-prior[1]));
            }
            prior[0]=ref.target_steer_deg; prior[1]=ref.target_wheel_rpm;
            hi=std::max(hi,prior[1]); lo=std::min(lo,prior[1]);
            double v=axis.w*DSD_DRIVE_DRIVE_RATIO*6.2831853*.0325/60;
            double x=v*cos(axis.angle*.017453293),y=v*sin(axis.angle*.017453293);
            vx+=x/3; vy+=y/3;
            omega+=(g.modules[i].x_m*y-g.modules[i].y_m*x)/(3*.25*.25);
        }
        if(t>=start && !r.stop) r.skew=std::max(r.skew,hi-lo);
        q.yaw+=.001*omega;
        q.x+=.001*(cos(q.yaw)*vx-sin(q.yaw)*vy);
        q.y+=.001*(sin(q.yaw)*vx+cos(q.yaw)*vy);
        if(path<0) baseline[t]=q;
        if(t>=start) {
            r.error=std::max(r.error,1000*std::hypot(q.x-baseline[t].x,q.y-baseline[t].y));
            if(t<start+width) r.distance+=std::hypot(vx,vy);
        }
    }
    return r;
}
}
int main(int argc,char **argv) {
    bool compare=argc==2 && !std::strcmp(argv[1],"--extrapolate");
    puts("speed,path,width,p,seed,stress,stop,error,steer,wheel,distance,skew");
    for(double v:{.3,.8,2.}) for (int seed=71;seed<91;seed++) {
        bool stress=seed%3==0;
        bool pulse=compare && seed>=75;
        run(v,seed,-1,0,0,stress,pulse);
        auto trial=[&](int path,int ms,double p=0) {
            auto a=run(v,seed,path,ms,p,stress,pulse);
            printf("%.1f,%d,%d,%g,%d,%d,%.0f,%.4f,%.4f,%.4f,%.3f,%.4f\n",v,path,ms,p,
                   seed,int(stress),a.stop,a.error,a.steer,a.wheel,a.distance,a.skew);
        };
        if(compare) {
            if(seed<79) for(int ms:{5,10,20,30,40}) { trial(1,ms); trial(10,ms); }
            continue;
        }
        for(double p:{.0001,.001,.01,.05}) trial(0,0,p);
        if(seed<75) {
            for(int path:{1,2,3,4,8}) for(int ms:{5,10,20,30,40,50,80,100,150,200}) trial(path,ms);
            for(int path:{5,6,7}) trial(path,5);
        }
    }
}
