// Offline checks at the production host/central/drive interfaces.
#include "../sil/v3_isaac_bridge.cpp"
#include <cassert>

using namespace dsd::central;
using namespace dsd::host;
constexpr float angles[]{150,270,30};

#ifndef REVIEW_OLD_DRIVE
static void tune() {
    drive_app_t d{};
    drive_init(&d,{},1,10);
    const auto &u=d.controller;
    const auto &c=u.config;
    assert(c.angle_kp_rpm_per_deg==5.5f && c.moving_angle_kp_rpm_per_deg==4.9f);
    assert(c.steer_position_friction_gain==0 && c.mode_integral_limit==2400);
    for (unsigned i=0;i<UNIT_STEER_GAIN_KNOT_COUNT;++i) {
        const auto &k=u.steer_gain_knots[i];
        assert(std::abs(k.mode_kp-(i ? 128.8f : 92.f))<.001f);
        assert(k.brake_kp_multiplier==1.35f && k.accel_ff_gain==1 && k.decel_ff_gain==1);
    }
}

#endif

// Independent lifted axes. Use the same rounded loads as swerve_plant.cpp.
// The light module is a sensitivity case, with no claim about tire forces.
struct Axis {
    double angle=0,s=0,w=0,is=0,iw=0;
    drive_sample_t sample() const {
        return {float(std::round(angle*4096/360)*360/4096),int16_t(std::lround((s+w)*19)),
                int16_t(std::lround((s-w)*19)),true,true,true,{}};
    }
    void advance(int i, const unit_control_output_t &o, double mass, double friction) {
        static constexpr double fit[][9]={
            {2.515,.174,373,10.30,1.900,.345,171,11.88,-.645},
            {2.889,1.140,343,11.82,2.164,.062,175,10.18,-.443},
            {3.065,.361,622,11.62,1.516,6.296,213,6.78,.584}};
        auto &p=fit[i];
        is+=(.5*(o.motor1_current+o.motor2_current)-is)/p[3];
        iw+=(.5*(o.motor1_current-o.motor2_current)-iw)/p[7];
        double ds=(is-friction*(p[1]*s+p[2]*std::tanh(s)))/(mass*p[0]);
        double dw=(iw-friction*(p[5]*w+p[6]*std::tanh(w))-mass*p[8]*ds)/(mass*p[4]);
        angle+=(s+.0005*ds)*.006*DSD_DRIVE_STEER_RATIO;
        s+=.001*ds;
        w+=.001*dw;
    }
};

template<class Step>
static void sticks(Sim &sim, Step step, int route, int light) {
    Axis axes[3]{};
    drive_app_t drives[3]{};
    for(int i=0;i<3;++i) {
        auto &d=drives[i];
        drive_init(&d,{nullptr,[](void*,uint16_t,const void*,uint8_t){return true;},
                       [](void*,int16_t,int16_t){return true;}},i+1,10+i);
        d.prepared=d.permitted=d.committed=true;
        drive_tick(&d,0,axes[i].sample());
    }
    double peak=0,jump=0;
    int waited=0,saturated=0;
    for(int k=0;k<800;++k) {
        double t=k*.005;
        for(int i=0;i<3;++i) {
            auto m=axes[i].sample();
            if(k%(light==-1 ? 1 : 5)==0)
                sim.in.wheels[i]={m.steer_deg,(m.rpm1-m.rpm2)*DSD_DRIVE_DRIVE_RATIO/38,true};
        }
        auto o=route==0 ? step(k%200<100 ? .8 : -.8,0,0,true) :
               route==1 ? step(.6*std::cos(6*t),.6*std::sin(6*t),0,true) :
               step(k%200<100 ? 0 : .8,0,k%200<100 ? 2 : 0,true);
        assert(o.op.state==OperationState::Running);
        for(int i=0;i<3;++i) {
            auto &m=o.allocation.modules[i];
            auto &d=drives[i];
            auto &r=d.active;
            waited+=m.held_at_zero_speed;
            assert(std::abs(.001*r.steer_mdeg-m.steer_unwrapped_deg)<2.702);
            jump=std::max(jump,std::abs(.001*r.wheel_rpm_milli-m.wheel_rpm));
            r.steer_mdeg=std::lround(1000*m.steer_unwrapped_deg);
            r.steer_rate_mdeg_s=std::lround(1000*m.steer_rate_deg_per_s);
            r.wheel_rpm_milli=std::lround(1000*m.wheel_rpm);
            r.wheel_accel_rpm_milli_s=std::lround(1000*m.wheel_accel_rpm_per_s);
            d.committed_ms=5*k+1;
            for(int j=0;j<5;++j) {
                auto obs=axes[i].sample();
                peak=std::max(peak,std::abs(.001*(r.steer_mdeg+.001*j*r.steer_rate_mdeg_s)-obs.steer_deg));
                drive_tick(&d,d.committed_ms+j,obs);
                assert(d.permitted);
                saturated+=d.output.torque_scaling_active;
                axes[i].advance(i,d.output,i==light ? .75 : 1,i==light ? .6 : 1);
            }
        }
    }
    std::printf("sticks %d light %d peak %.2f jump %.2f held %d saturation %d\n",
                route,light,peak,jump,waited,saturated);
}

static void teleop(int waiting, int action) {
    Sim s(angles,{},1,1400);
    auto &safe=s.in.safety;
    safe.configuration_ok=safe.estop_ok=safe.motors_ready=safe.drives_ok=safe.odometry_ok=true;
    for(auto &w:s.in.wheels) w={0,0,true};
    assert(s.core.bind_source(2,1));
    uint64_t now=0;
    auto step=[&](float x=0,float y=0,float omega=0,bool r1=true) -> RtOutput {
        uint16_t flags=Connected|(r1 ? R1 : 0)|(!x&&!y&&!omega ? Neutral : 0);
        TeleopInput p{s.packet+1,0,flags,x,y,omega};
        assert(s.send(now,TELEOP_INPUT,&p,sizeof p));
        auto out=s.core.step(now,s.in);
        now+=5000;
        return out;
    };
    auto arm=[&](){
        assert(step().op.state==OperationState::Off);
        assert(s.mode(now,ARM));
        auto start=step();
        assert(start.op.start_accepted);
        safe.prepared_epoch=start.op.epoch;
        step(); step();
        auto o=step();
        assert(o.op.state==OperationState::Ready);
        for(int i=0;i<3;++i)
            assert(o.allocation.modules[i].steer_unwrapped_deg==s.in.wheels[i].steer_unwrapped_deg);
        assert(s.mode(now,RUN_TELEOP));
        step();
    };
    arm();
    if(action>=4) return sticks(s,step,action-4,waiting);
    for(int k=0;k<40;++k) step(.8f);
    // External rotation holds some wheels above the flip threshold.
    for(int i=0;i<waiting;++i) s.in.wheels[i].wheel_rpm=31;
    RtOutput out{};
    for(int k=0;k<400;++k) {
        out=step(-.8f);
        assert(out.op.state==OperationState::Running);
        if(k>=41) for(int i=0;i<waiting;++i) {
            auto &m=out.allocation.modules[i];
            assert(!m.wheel_rpm && !m.wheel_accel_rpm_per_s && !m.steer_rate_deg_per_s && !m.flipped);
        }
    }
    if(action==1) {
        s.in.wheels[0].valid=false;
        assert(step(-.8f).op.state==OperationState::Fault);
        s.in.wheels[0].valid=true;
        assert(!step(-.8f).op.output_permitted);
    } else if(action==2) {
        assert(s.mode(now,STOP));
        for(int i=0;i<45;++i) {
            auto o=step(-.8f);
            assert(o.op.state==OperationState::Stopping && o.allocation.modules[0].wheel_rpm==0);
        }
        safe.stop_confirmed=true;
        for(auto &w:s.in.wheels) w={725,0,true};
        assert(step().op.state==OperationState::Off);
        safe.stop_confirmed=false;
        arm();
    } else if(action==3) {
        UpperGoal goal{17.5f,-32,-125,CAN1_GRIP_OPEN,1};
        for(int i=0;i<100;++i) {
            assert(s.send(now,UPPER_GOAL,&goal,sizeof goal));
            assert(!step(0,0,0,false).upper_motion);
        }
        for(auto &w:s.in.wheels) w.wheel_rpm=0;
        for(int i=0;i<=20;++i) {
            assert(s.send(now,UPPER_GOAL,&goal,sizeof goal));
            auto o=step(0,0,0,false);
            assert(o.upper_motion==(i==20));
            for(auto &m:o.allocation.modules) assert(!m.wheel_rpm);
        }
    } else {
        // Equal-weight rigid-body projection, not a contact simulation.
        double vx=0,wz=0,lat=0;
        auto cfg=default_coordinator_config();
        for(int i=0;i<3;++i) {
            double v=out.allocation.modules[i].wheel_rpm*DSD_DRIVE_WHEEL_RADIUS_M*M_PI/30;
            vx+=v/3;
            wz-=v*cfg.modules[i].y_m/(3*.25*.25);
        }
        for(auto &g:cfg.modules) lat=std::max(lat,std::abs(wz*g.x_m));
        s.in.wheels[0].wheel_rpm=30;
        auto first=step(-.8f).allocation.modules[0];
        std::printf("wait %d vx %.4f yaw %.4f lateral %.4f release %.3f rpm\n",
                    waiting,vx,wz,lat,first.wheel_rpm);
        // Isolate the release with a fresh PI, no stored integral.
        drive_app_t d{};
        drive_init(&d,{nullptr,[](void*,uint16_t,const void*,uint8_t){return true;},
                       [](void*,int16_t,int16_t){return true;}},1,1);
        d.prepared=d.permitted=d.committed=true;
        drive_tick(&d,0,{0,0,0,true,true,true,{}});
        d.active.wheel_rpm_milli=std::lround(1000*first.wheel_rpm);
        drive_tick(&d,1,{0,195,-195,true,true,true,{}});
        assert(d.permitted);
        std::printf("release current %d %d\n",d.output.motor1_current,d.output.motor2_current);
        for(int k=0;k<80;++k) {
            s.in.wheels[0].wheel_rpm=k%2 ? 29 : 31;
            assert(step(-.8f).allocation.modules[0].flipped);
        }
    }
}

// Replacement chunks turn a mechanically restrained wheel to 94 degrees.
// Then force motion away from the held reference while commits are absent.
static void loss(int gap, float rate, bool omit_stage) {
    Sim s(angles,{},1,1400);
    assert(v3_sim_arm_and_seed(&s,0,front));
    auto &d=s.drive[0];
    for(unsigned ms=30;ms<230;++ms) {
        if(ms%5==0) {
            auto now=1000*ms;
            if(ms%20==10) {
                TrajectoryChunk c{ms,s.epoch,now,1,{}};
                c.segments[0].duration_us=60000;
                c.segments[0].vx=-.07f;
                c.segments[0].vy=1;
                assert(s.send(now,TRAJECTORY_CHUNK,&c,c.size()));
                assert(!s.send(now+1,TRAJECTORY_CHUNK,&c,c.size()));
            }
            s.in.wheels[0].wheel_rpm=31;
            assert(s.pad(now));
            auto &o=s.core.step(now,s.in);
            assert(o.op.state==OperationState::Running && s.commit(now,o));
        }
        drive_tick(&d,ms,{front[0],203,-203,true,true,true,{}});
        assert(d.permitted);
    }
    if(omit_stage) {
        drive_v2_commit_t c{boot,s.epoch,++s.sequence,230000};
        drive_rx(&d,230,V2_COMMIT,&c,sizeof c);
        assert(!d.permitted && (d.errors & (1<<9)));
        return;
    }
    for(int age=5;age<=gap && d.permitted;++age) {
        auto steer=front[0]-rate*.001f*age;
        int16_t rotor=std::lround(-rate*19/(6*DSD_DRIVE_STEER_RATIO));
        drive_tick(&d,225+age,{steer,int16_t(rotor+203),int16_t(rotor-203),true,true,true,{}});
    }
    std::printf("CAN age %u rate %.0f error %u\n",d.last_ms-225,rate,d.errors);
    if(!d.permitted) assert(!d.output.motor1_current && !d.output.motor2_current);
    if(gap>=50 && !rate) assert(d.errors & (1<<10));
    else if(rate*gap*.001f>26) assert(d.errors==1);
    else assert(d.permitted);
}

// Exercise fast and late central ticks, dropped COMMITs and a replacement
// inside the previous 60 ms chunk. Healthy feedback is not synthesized here:
// the shaft is mechanically held, and sampled speed is zero.
static void skips(int period_ms, int skip) {
    Sim s(angles,{},1,1400);
    assert(v3_sim_arm_and_seed(&s,0,front));
    int last=0;
    double jump=0;
    for(int ms=26;ms<=260;++ms) {
        if(ms>=30 && (ms-30)%period_ms==0) {
            int k=(ms-30)/period_ms;
            uint64_t now=ms*1000;
            TrajectoryChunk c{uint32_t(k+2),s.epoch,now,1,{}};
            c.segments[0].duration_us=60000;
            c.segments[0].vy=k<20 ? 1 : -1;
            assert(s.send(now,TRAJECTORY_CHUNK,&c,c.size()));
            c.chunk_seq++;
            assert(!s.send(now+1,TRAJECTORY_CHUNK,&c,c.size()));
            assert(s.pad(now));
            auto &o=s.core.step(now,s.in);
            assert(o.op.state==OperationState::Running);
            if(k>0 && k<=skip) ++s.sequence;
            else {
                assert(s.commit(now,o));
                int target=s.drive[0].active.steer_mdeg+60000;
                jump=std::max(jump,.001*std::abs(target-last));
                last=target;
            }
        }
        for(int i=0;i<3;++i) {
            auto &d=s.drive[i];
            drive_tick(&d,ms,{front[i],0,0,true,true,true,{}});
            assert(d.permitted);
        }
    }
    std::printf("period %d skips %d max received jump %.3f\n",period_ms,skip,jump);
    assert(jump<=2.701*(1+skip));
}

// Falsify the isolated-axis stop with the same velocity request through
// Central. Three 5 ms segments repeat every 5 ms, replacing the preview.
static void through_central(int amplitude, int feedback_ms) {
    Sim sim(angles,{},1,1400);
    assert(v3_sim_arm_and_seed(&sim,0,front));
    Axis a[3]{};
    for(int i=0;i<3;++i) a[i].angle=front[i];
    int held=0;
    double peak=0,release=0;
    bool waiting=false;
    for(int ms=0;ms<3500;++ms) {
        uint64_t now=(ms+30)*1000;
        if(ms%5==0) {
            if(ms%feedback_ms==0) for(int i=0;i<3;++i) {
                auto m=a[i].sample();
                sim.in.wheels[i]={m.steer_deg-front[i],sign[i]*(m.rpm1-m.rpm2)*DSD_DRIVE_DRIVE_RATIO/38,true};
            }
            TrajectoryChunk c{uint32_t(ms+2),sim.epoch,now,3,{}};
            for(int j=0;j<3;++j) {
                auto &seg=c.segments[j];
                seg.duration_us=5000;
                double t=(ms+j*5)*.001-.2;
                if(t<=0 || t>=2) continue;
                double q=2*M_PI*t;
                double theta=amplitude*M_PI/180*(1-std::cos(q));
                double rate=amplitude*M_PI/180*2*M_PI*std::sin(q);
                double speed=550*M_PI*DSD_DRIVE_WHEEL_RADIUS_M/30;
                seg.vx=speed*std::sin(q)*std::cos(theta);
                seg.vy=speed*std::sin(q)*std::sin(theta);
                seg.ax=speed*2*M_PI*std::cos(q)*std::cos(theta)-rate*seg.vy;
                seg.ay=speed*2*M_PI*std::cos(q)*std::sin(theta)+rate*seg.vx;
            }
            assert(sim.send(now,TRAJECTORY_CHUNK,&c,c.size()));
            assert(sim.pad(now));
            auto &o=sim.core.step(now,sim.in);
            assert(o.op.state==OperationState::Running && sim.commit(now,o));
            auto &u=o.allocation.modules[2];
            if(waiting) release=std::max(release,double(std::abs(u.wheel_rpm)));
            // Remove the exact half-period zero crossings from the wait count.
            waiting=ms>200 && ms<2200 && (ms-200)%500!=0 && u.held_at_zero_speed;
            held+=waiting;
        }
        for(int i=0;i<3;++i) {
            auto &d=sim.drive[i];
            auto &r=d.active;
            auto m=a[i].sample();
            double t=(ms%5)*.001;
            double target=.001*(r.steer_mdeg+t*(r.steer_rate_mdeg_s+.5*t*r.steer_accel_mdeg_s2));
            peak=std::max(peak,std::abs(target-m.steer_deg));
            drive_tick(&d,now/1000,m);
            if(!d.permitted) {
                std::printf("inhibit %d %d %d ms wheel %d error %u peak %.3f\n",
                            amplitude,feedback_ms,ms,i+1,d.errors,peak);
                assert(!d.output.motor1_current && !d.output.motor2_current);
                assert(d.permitted);
            }
            a[i].advance(i,d.output,i==2 ? 1.3 : 1,i==2 ? 1.5 : 1);
        }
    }
    std::printf("central amplitude %d feedback %d peak %.3f held %d release %.3f\n",
                amplitude,feedback_ms,peak,held,release);
}

int main() {
#ifndef REVIEW_OLD_DRIVE
    tune();
#endif
    for(int amp=70;amp<=85;++amp) for(int ms:{5,25}) through_central(amp,ms);
    for(int w=1;w<=3;++w) teleop(w,0);
    for(int a=1;a<=3;++a) teleop(1,a);
    for(int a=4;a<=6;++a) for(int i=-2;i<3;++i) teleop(i,a);
    skips(3,0); skips(5,1); skips(5,8); skips(10,3);
    loss(5,0,true);
    loss(50,0,false);
    loss(45,540,false);
    loss(49,540,false);
    loss(45,600,false);
    return 0;
}
