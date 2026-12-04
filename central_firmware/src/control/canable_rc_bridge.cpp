// C ABI for the mini PC adapter; same policy, IK and trajectory as MCU/SIL.
#include "control/operation_controller.h"
#include "control/swerve_coordinator.h"
#include "control/steer_trajectory.h"
#include "control/yaw_feedback.h"
#include <cmath>
using namespace dsd::central;
struct RcBridge {
    OperationController operation;
    CoordinatorConfig config=default_coordinator_config();
    CoordinatorState coordinator={};
    SteerTrajectoryState steer[3]={};
    float destination[3]={}, wheel[3]={};
    bool moving=false;
    explicit RcBridge(uint64_t boot):operation(boot){operation.bind_source(boot,1);}
    uint64_t boot=0, token=1;
};
namespace {
constexpr float kSyncLeadRpm=80.0f;
// High-response RC profile (2026-11-16 user: 3-4x). Unit FW guards are 2x these.
constexpr float kSteerRateDps=270.0f, kSteerAccelDps2=1440.0f, kSteerJerkDps3=20000.0f;
constexpr float kWheelAccelRpmPerS=1000.0f;
constexpr float kSteerTrackingOmega=15.0f;
SteerTrajectoryConfig rc_steer_config(){
    auto cfg=default_steer_trajectory_config();cfg.max_rate_deg_per_s=kSteerRateDps;
    cfg.max_accel_deg_per_s2=cfg.max_decel_deg_per_s2=kSteerAccelDps2;cfg.max_jerk_deg_per_s3=kSteerJerkDps3;
    // Linear tracking near the destination: heading hold moves the parallel
    // destinations slowly; bang-bang alone hunted at 3.5 Hz (ground 2026-11-20).
    cfg.tracking_omega_rad_s=kSteerTrackingOmega;
    return cfg;
}
// Wheel scale from how far a unit lags its *current* trajectory reference
// (not the final stick destination). Full speed within 5deg, smooth cosine
// taper to 0 at 30deg. Applied to all wheels together so no unit is dragged.
float alignment_scale(float reference_deg,float feedback_deg){
    float e=std::fabs(std::remainder(reference_deg-feedback_deg,360.0f));
    if(!std::isfinite(e)||e>=30)return 0;
    if(e<=5)return 1;
    return .5f+.5f*std::cos(3.14159265f*(e-5)/25);
}
constexpr float kMaxYawRatio=.2f, kDegToRad=3.14159265f/180.0f;
int parallel_core(RcBridge &p,float wheel,float angle,float yaw_rpm,const float tangent[3],uint32_t track,uint32_t mask,
                  const float feedback[6],float dt,float out[12]){
    if(!std::isfinite(wheel)||!std::isfinite(angle)||std::fabs(angle)>90||!(dt>0)||dt>.03f||!mask||(mask&~7u))return 0;
    const auto cfg=rc_steer_config();
    // Per-unit angle offset and speed factor of wheel*u(angle)+yaw*u(tangent),
    // expressed relative to the common heading (offset within +-90deg).
    float offset[3]={0,0,0},factor[3]={1,1,1};
    const float yaw_limit=kMaxYawRatio*std::fabs(wheel);
    if(yaw_rpm>yaw_limit)yaw_rpm=yaw_limit;
    if(yaw_rpm<-yaw_limit)yaw_rpm=-yaw_limit;
    if(wheel!=0&&yaw_rpm!=0){
        const float a=angle*kDegToRad;
        for(int j=0;j<3;++j){
            const float t=tangent[j]*kDegToRad;
            const float x=wheel*std::cos(a)+yaw_rpm*std::cos(t),y=wheel*std::sin(a)+yaw_rpm*std::sin(t);
            float rel=std::remainder(std::atan2(y,x)/kDegToRad-angle,360.0f),mag=std::sqrt(x*x+y*y);
            if(std::fabs(rel)>90){rel=std::remainder(rel+180.0f,360.0f);mag=-mag;}
            offset[j]=rel;factor[j]=mag/wheel;
        }
    }
    float scale=1,available=469.0f*32.0f/11.0f;
    for(int j=0;j<3;++j){
        if(!std::isfinite(feedback[j])||!p.steer[j].initialized)return 0;
        if(track){
            const float d=angle+offset[j];
            p.destination[j]=d+360.0f*std::floor((p.steer[j].position_unwrapped_deg-d)/360.0f+.5f);
            const int steps=static_cast<int>(std::ceil(dt/.005f));
            for(int k=0;k<steps;++k)
                if(!advance_steer_trajectory(cfg,p.destination[j],dt/steps,&p.steer[j]))return 0;
        }else{
            p.destination[j]=p.steer[j].position_unwrapped_deg;
            reset_steer_trajectory(&p.steer[j],p.destination[j]);
        }
        if(mask&(1u<<j)){
            const float s=alignment_scale(p.steer[j].position_unwrapped_deg,feedback[j]);
            if(s<scale)scale=s;
            float budget=(469.0f-std::fabs(p.steer[j].rate_deg_per_s/6.0f)/(8.0f/11.0f))*(32.0f/11.0f)/factor[j];
            if(budget<available)available=budget;
        }
    }
    // Parallel steer drives every wheel along one body heading, so the units'
    // references must also agree with each other. Each unit only tracking its
    // *own* reference is not enough: trajectories start from each unit's actual
    // angle, and dev11 ground r01 drove ID2 65deg off the others for ~1.8s.
    // The references sweep together during normal steering (spread 0), so this
    // does not block steering while travelling.
    if(track){
        int first=-1;
        for(int j=0;j<3;++j){
            if(!(mask&(1u<<j)))continue;
            if(first<0){first=j;continue;}
            // Compare references net of the intended yaw offsets.
            const float s=alignment_scale(p.steer[j].position_unwrapped_deg-offset[j],
                                          p.steer[first].position_unwrapped_deg-offset[first]);
            if(s<scale)scale=s;
        }
    }
    float goal=track?wheel*scale:0;
    if(goal>available)goal=available;
    if(goal<-available)goal=-available;
    // Slowest-wheel sync (ADR: synchronize to the slowest module). All wheels
    // share one body speed in parallel steer, so a weak/high-friction unit
    // (ID2, dev11 ground r01) is dragged when the others run ahead. The target
    // may lead the slowest wheel's measured speed by at most kSyncLeadRpm in
    // the commanded direction; deceleration is never limited.
    if(goal!=0){
        const float dir=goal>0?1.0f:-1.0f;
        float slowest=1e9f;
        for(int j=0;j<3;++j){
            if(!(mask&(1u<<j)))continue;
            const float a=std::isfinite(feedback[j+3])?feedback[j+3]/factor[j]*dir:0.0f;
            if(a<slowest)slowest=a;
        }
        const float cap=(slowest>0?slowest:0)+kSyncLeadRpm;
        if(goal*dir>cap)goal=dir*cap;
    }
    for(int j=0;j<3;++j){
        float delta=goal*factor[j]-p.wheel[j],limit=kWheelAccelRpmPerS*dt;
        p.wheel[j]+=delta>limit?limit:(delta<-limit?-limit:delta);
        out[4*j]=p.steer[j].position_unwrapped_deg;out[4*j+1]=p.steer[j].rate_deg_per_s;
        out[4*j+2]=p.steer[j].accel_deg_per_s2;out[4*j+3]=p.wheel[j];
    }
    return 1;
}
}
extern "C" {
void *rc_create(uint64_t boot){auto p=new RcBridge(boot);p->boot=boot;p->config.planned_motor_rpm=469.0f;return p;}
void rc_rebind(void *context){auto &p=*static_cast<RcBridge*>(context);p.operation.bind_source(p.boot,++p.token);}
void rc_destroy(void *context){delete static_cast<RcBridge*>(context);}
void rc_policy(void *context,uint32_t now,uint64_t sequence,uint32_t age,uint32_t buttons,
               uint32_t health,uint64_t prepared,uint64_t out[4]){
    auto &p=*static_cast<RcBridge*>(context);OperationInputs i;
    i.input.source_boot=p.boot;i.input.connection_token=p.token;i.input.sequence=sequence;i.input.age_ms=age;
    i.input.connected=buttons&1;i.input.options=buttons&2;i.input.circle=buttons&4;
    i.input.r1=buttons&8;i.input.axes_neutral=buttons&16;
    i.estop_ok=health&1;i.drives_ok=health&2;i.odometry_ok=health&4;
    i.configuration_ok=health&8;i.motors_ready=health&16;i.stop_confirmed=health&32;i.prepared_epoch=prepared;
    auto r=p.operation.step(now,i);
    out[0]=(r.prepare_requested?1:0)|(r.output_permitted?2:0)|(r.track_operator?4:0)|
        (r.start_accepted?8:0)|(r.start_rejected?16:0)|(r.motor_power_enable?32:0);
    out[1]=r.epoch;out[2]=static_cast<uint64_t>(r.state);out[3]=static_cast<uint64_t>(r.reason);
}
void rc_seed(void *context,const float angles[3]){
    auto &p=*static_cast<RcBridge*>(context);reset_coordinator_state(&p.coordinator);
    p.moving=false;
    for(int j=0;j<3;++j){reset_steer_trajectory(&p.steer[j],angles[j]);p.destination[j]=angles[j];p.wheel[j]=0;}
}
static int twist_targets(RcBridge &p, const CoordinatorConfig &geometry,
                         const Twist2d &twist, float wheel_cap, bool account_for_steering,
                         const float feedback[6], float dt, float out[12]){
    ModuleFeedback f[3];
    for(int j=0;j<3;++j)f[j]={feedback[j],feedback[j+3],true};
    CoordinatorOutput targets;
    if(!coordinate_twist(geometry,twist,{0,0,0},f,&p.coordinator,&targets))return 0;
    const auto cfg=rc_steer_config();
    bool zero=std::fabs(twist.vx_mps)+std::fabs(twist.vy_mps)+std::fabs(twist.omega_rad_per_s)<.00001f;
    float scale=1;
    for(int j=0;j<3;++j){
        if(!zero && !targets.modules[j].held_at_zero_speed)
            p.destination[j]=targets.modules[j].steer_unwrapped_deg;
        else if(zero && p.moving){p.destination[j]=p.steer[j].position_unwrapped_deg;reset_steer_trajectory(&p.steer[j],p.destination[j]);}
        const int steps=static_cast<int>(std::ceil(dt/.005f));
        for(int k=0;k<steps;++k)
            if(!advance_steer_trajectory(cfg,p.destination[j],dt/steps,&p.steer[j]))return 0;
        const float s=alignment_scale(p.steer[j].position_unwrapped_deg,feedback[j]);
        if(s<scale)scale=s;
    }
    float goal[3]={}, common_scale=1.0f;
    for(int j=0;j<3;++j){
        // Project the IK wheel speed onto where the steer reference points now,
        // so a module still rotating toward its destination does not push sideways.
        const float lag=std::remainder(p.destination[j]-p.steer[j].position_unwrapped_deg,360.0f);
        const float along=std::fabs(lag)>=90?0:std::cos(lag*3.14159265f/180);
        goal[j]=zero?0:targets.modules[j].wheel_rpm*scale*along;
        float available=wheel_cap;
        if(account_for_steering){
            const float steer_motor_rpm=std::fabs(p.steer[j].rate_deg_per_s)/(6.0f*geometry.steer_ratio);
            const float motor_budget=std::fmax(0.0f,geometry.planned_motor_rpm-steer_motor_rpm);
            available=std::fmin(available,motor_budget*geometry.drive_ratio);
        }
        if(std::fabs(goal[j])>available)
            common_scale=std::fmin(common_scale,available/std::fabs(goal[j]));
    }
    for(int j=0;j<3;++j){
        float delta=goal[j]*common_scale-p.wheel[j],limit=kWheelAccelRpmPerS*dt;
        p.wheel[j]+=delta>limit?limit:(delta<-limit?-limit:delta);
        out[j*4]=p.steer[j].position_unwrapped_deg;out[j*4+1]=p.steer[j].rate_deg_per_s;
        out[j*4+2]=p.steer[j].accel_deg_per_s2;out[j*4+3]=p.wheel[j];
    }
    p.moving=!zero;
    return 1;
}
int rc_targets(void *context,float vx,float vy,float omega,const float feedback[6],float dt,float out[12]){
    auto &p=*static_cast<RcBridge*>(context);
    if(!(dt>0)||dt>.03f)return 0;
    return twist_targets(p,p.config,{vx,vy,omega},469.0f*32.0f/11.0f,false,feedback,dt,out);
}

// The manual runner supplies the same calibrated tangent headings as pure spin.
int rc_blended_targets(void *context,float travel,float angle,float yaw,float wheel_cap,
                       const float tangents[3],const float feedback[6],float dt,float out[12]){
    if(!std::isfinite(travel)||!std::isfinite(angle)||!std::isfinite(yaw)||
       !std::isfinite(wheel_cap)||wheel_cap<0||!(dt>0)||dt>.03f)return 0;
    auto &p=*static_cast<RcBridge*>(context);
    auto geometry=p.config;
    for(int j=0;j<3;++j){
        if(!std::isfinite(tangents[j])||!std::isfinite(feedback[j])||
           !std::isfinite(feedback[j+3])||!p.steer[j].initialized)return 0;
        const float radial=(tangents[j]-90.0f)*kDegToRad;
        geometry.modules[j].x_m=kProjectModuleRadiusM*std::cos(radial);
        geometry.modules[j].y_m=kProjectModuleRadiusM*std::sin(radial);
    }
    const float rpm_to_mps=2.0f*3.14159265f*kProjectWheelRadiusM/60.0f;
    const float heading=angle*kDegToRad;
    return twist_targets(p,geometry,{travel*rpm_to_mps*std::cos(heading),
                                   travel*rpm_to_mps*std::sin(heading),
                                   yaw*rpm_to_mps/kProjectModuleRadiusM},
                         wheel_cap,true,feedback,dt,out);
}

int rc_parallel_targets(void *context,float wheel,float angle,uint32_t track,uint32_t mask,
                        const float feedback[6],float dt,float out[12]){
    const float tangent[3]={0,0,0};
    return parallel_core(*static_cast<RcBridge*>(context),wheel,angle,0,tangent,track,mask,feedback,dt,out);
}

// Parallel steer plus a small body yaw-rate correction (heading hold from the
// ODOM gyro-fused pose). yaw_rpm is the tangential wheel speed of the rotation
// (+ = CCW body rotation); tangent[j] is each unit's CCW tangent heading (same
// as rc_spin_targets). Module vector = wheel*u(angle) + yaw_rpm*u(tangent[j]).
// The correction is limited to kMaxYawRatio of |wheel| (about 11deg of
// per-unit angle offset), and ignored without travel. yaw_rpm=0 is exactly
// rc_parallel_targets.
int rc_parallel_yaw_targets(void *context,float wheel,float angle,float yaw_rpm,const float tangent[3],
                            uint32_t track,uint32_t mask,const float feedback[6],float dt,float out[12]){
    if(!std::isfinite(yaw_rpm)||!tangent)return 0;
    for(int j=0;j<3;++j)if(!std::isfinite(tangent[j]))return 0;
    return parallel_core(*static_cast<RcBridge*>(context),wheel,angle,yaw_rpm,tangent,track,mask,feedback,dt,out);
}

// In-place rotation. heading[j] is each unit's CCW tangent heading in the body
// frame (deg); wheel_rpm is the signed tangential wheel speed (+ = CCW body
// rotation). Each unit takes heading or heading+180 (wheel sign flipped),
// whichever is nearer its current reference. Wheels are gated on every unit's
// *actual* angle reaching its own destination (a posture change, unlike the
// parallel sweep) and synchronized to the slowest wheel.
int rc_spin_targets(void *context,float wheel_rpm,const float heading[3],uint32_t track,uint32_t mask,
                    const float feedback[6],float dt,float out[12]){
    if(!std::isfinite(wheel_rpm)||!(dt>0)||dt>.03f||!mask||(mask&~7u))return 0;
    auto &p=*static_cast<RcBridge*>(context);
    const auto cfg=rc_steer_config();
    float scale=1,flip[3]={1,1,1};
    for(int j=0;j<3;++j){
        if(!std::isfinite(feedback[j])||!std::isfinite(heading[j])||!p.steer[j].initialized)return 0;
        if(track){
            const float cur=p.steer[j].position_unwrapped_deg;
            float d=cur+std::remainder(heading[j]-cur,360.0f);
            if(std::fabs(d-cur)>90){d+=d>cur?-180.0f:180.0f;flip[j]=-1;}
            p.destination[j]=d;
            const int steps=static_cast<int>(std::ceil(dt/.005f));
            for(int k=0;k<steps;++k)
                if(!advance_steer_trajectory(cfg,p.destination[j],dt/steps,&p.steer[j]))return 0;
        }else{
            p.destination[j]=p.steer[j].position_unwrapped_deg;
            reset_steer_trajectory(&p.steer[j],p.destination[j]);
        }
        if(mask&(1u<<j)){
            const float s=alignment_scale(p.destination[j],feedback[j]);
            if(s<scale)scale=s;
        }
    }
    float goal=track?wheel_rpm*scale:0;
    const float max_wheel_rpm=469.0f*32.0f/11.0f;
    if(goal>max_wheel_rpm)goal=max_wheel_rpm;
    if(goal<-max_wheel_rpm)goal=-max_wheel_rpm;
    if(goal!=0){
        const float dir=goal>0?1.0f:-1.0f;
        float slowest=1e9f;
        for(int j=0;j<3;++j){
            if(!(mask&(1u<<j)))continue;
            const float a=std::isfinite(feedback[j+3])?feedback[j+3]*flip[j]*dir:0.0f;
            if(a<slowest)slowest=a;
        }
        const float cap=(slowest>0?slowest:0)+kSyncLeadRpm;
        if(goal*dir>cap)goal=dir*cap;
    }
    for(int j=0;j<3;++j){
        float delta=goal*flip[j]-p.wheel[j],limit=kWheelAccelRpmPerS*dt;
        p.wheel[j]+=delta>limit?limit:(delta<-limit?-limit:delta);
        out[4*j]=p.steer[j].position_unwrapped_deg;out[4*j+1]=p.steer[j].rate_deg_per_s;
        out[4*j+2]=p.steer[j].accel_deg_per_s2;out[4*j+3]=p.wheel[j];
    }
    return 1;
}

// ODOM yaw feedback (shared core control/yaw_feedback). One context per run.
struct RcYawFeedback {
    YawFeedbackConfig config=default_yaw_feedback_config();
    YawSignState sign;HeadingHoldState hold;SpinRateState spin;
};
namespace {
YawPose make_pose(uint32_t valid,float yaw,float rate,uint64_t boot,uint32_t epoch,uint32_t config){
    YawPose p;p.valid=valid!=0;p.yaw_deg=yaw;p.yaw_rate_deg_s=rate;p.boot=boot;p.epoch=epoch;p.config=config;return p;
}
int current_sign(const RcYawFeedback &y){return yaw_sign_confirmed(y.sign)?y.sign.sign:0;}
}
void *rc_yaw_create(int verified_sign){
    auto y=new RcYawFeedback();reset_yaw_sign(&y->sign,verified_sign);reset_heading_hold(&y->hold);reset_spin_rate(&y->spin);return y;
}
void rc_yaw_use_low_speed_spin_profile(void *context){
    auto &y=*static_cast<RcYawFeedback*>(context);
    y.config.spin_min_rpm=8.0f;
    y.config.spin_kp=0.25f;
    y.config.spin_ki=0.0f;
    y.config.spin_max_correction=0.15f;
    y.config.sign_min_rpm=8.0f;
    y.config.sign_min_rate_deg_s=3.0f;
    reset_spin_rate(&y.spin);
}
void rc_yaw_use_low_speed_hold_profile(void *context){
    auto &y=*static_cast<RcYawFeedback*>(context);
    y.config.hold_min_travel_rpm=8.0f;
    y.config.hold_kp=1.0f;
    y.config.hold_ki=0.5f;   // 2026-11-20 r03: P-only left a constant -1.3deg offset (1.7rpm disturbance); Kp1+Ki0.5 = zeta 0.71
    y.config.hold_max_ratio=0.20f;   // 2026-11-20 r02: 10% saturated 49%/88% of the legs once the steer hunt was gone
    y.config.hold_diverge_deg=10.0f;
    // Ground traces showed a 3.5 Hz component in the commanded steering rate.
    y.config.hold_output_filter_tau_s=0.25f;
    reset_heading_hold(&y.hold);
}
// Live heading-hold tuning between automatic trials (vehicle stationary).
// Rejects non-finite / out-of-envelope values; the bridge's 20% yaw clamp
// (kMaxYawRatio) still bounds the output. Resets the hold state.
// Rate loop / learned feedforward (2026-11-20). Keeps the current gains; resets
// the hold state but sets the feedforward ratio to ff_init.
int rc_yaw_set_hold_ext(void *context,float rate_kr,float ff_learn_per_s,float ff_init){
    auto &y=*static_cast<RcYawFeedback*>(context);
    // ff_init NaN = keep the current (learned) ratio.
    const bool keep=std::isnan(ff_init);
    if(!std::isfinite(rate_kr)||!std::isfinite(ff_learn_per_s)||(!keep&&!std::isfinite(ff_init)))return 0;
    if(rate_kr<0||rate_kr>4||ff_learn_per_s<0||ff_learn_per_s>2||(!keep&&std::fabs(ff_init)>y.config.hold_ff_max_ratio))return 0;
    y.config.hold_rate_kr=rate_kr;y.config.hold_ff_learn_per_s=ff_learn_per_s;
    const float ff=keep?y.hold.ff_ratio:ff_init;
    reset_heading_hold(&y.hold);y.hold.ff_ratio=ff;
    return 1;
}
float rc_yaw_hold_ff_ratio(void *context){return static_cast<RcYawFeedback*>(context)->hold.ff_ratio;}
int rc_yaw_set_hold(void *context,float kp,float ki,float max_ratio,float output_tau_s){
    auto &y=*static_cast<RcYawFeedback*>(context);
    if(!std::isfinite(kp)||!std::isfinite(ki)||!std::isfinite(max_ratio)||!std::isfinite(output_tau_s))return 0;
    if(kp<0||kp>4||ki<0||ki>4||max_ratio<=0||max_ratio>kMaxYawRatio||output_tau_s<0||output_tau_s>1)return 0;
    y.config.hold_kp=kp;y.config.hold_ki=ki;y.config.hold_max_ratio=max_ratio;y.config.hold_output_filter_tau_s=output_tau_s;
    const float ff=y.hold.ff_ratio;   // a learned feedforward is a robot property: keep it across retunes
    reset_heading_hold(&y.hold);y.hold.ff_ratio=ff;
    return 1;
}
void rc_yaw_destroy(void *context){delete static_cast<RcYawFeedback*>(context);}
float rc_yaw_rpm_per_rad_s(void *context){return static_cast<RcYawFeedback*>(context)->config.rpm_per_rad_s;}
// status[0]=sign (0 unknown) [1]=sign failed [2]=hold disabled [3]=effective sign used by the loops
void rc_yaw_status(void *context,int32_t status[4]){
    auto &y=*static_cast<RcYawFeedback*>(context);
    status[0]=y.sign.sign;status[1]=y.sign.failed;status[2]=y.hold.disabled;status[3]=current_sign(y);
}
void rc_yaw_sign_update(void *context,uint32_t now_ms,float applied_rpm,float slowest_rpm,
                        uint32_t valid,float rate_deg_s){
    auto &y=*static_cast<RcYawFeedback*>(context);
    update_yaw_sign(y.config,&y.sign,now_ms,applied_rpm,slowest_rpm,make_pose(valid,0,rate_deg_s,0,0,0));
}
void rc_yaw_hold_release(void *context){release_heading_hold(&static_cast<RcYawFeedback*>(context)->hold);}
// diag[0]=active [1]=target_deg [2]=error_deg [3]=rate_rad_s
static float yaw_hold(void *context,uint32_t now_ms,float dt,float travel_rpm,uint32_t valid,float yaw_deg,
                      float rate_deg_s,uint64_t boot,uint32_t epoch,uint32_t config,float diag[4],
                      const float *target_deg){
    auto &y=*static_cast<RcYawFeedback*>(context);
    const float out=step_heading_hold(y.config,&y.hold,now_ms,dt,travel_rpm,
                                      make_pose(valid,yaw_deg,rate_deg_s,boot,epoch,config),current_sign(y),target_deg);
    diag[0]=y.hold.active;diag[1]=y.hold.has_target?y.hold.target_deg:NAN;diag[2]=y.hold.error_deg;diag[3]=y.hold.rate_rad_s;
    return out;
}
float rc_yaw_hold(void *context,uint32_t now_ms,float dt,float travel_rpm,uint32_t valid,float yaw_deg,
                  float rate_deg_s,uint64_t boot,uint32_t epoch,uint32_t config,float diag[4]){
    return yaw_hold(context,now_ms,dt,travel_rpm,valid,yaw_deg,rate_deg_s,boot,epoch,config,diag,nullptr);
}
float rc_yaw_hold_target(void *context,uint32_t now_ms,float dt,float travel_rpm,uint32_t valid,float yaw_deg,
                         float rate_deg_s,uint64_t boot,uint32_t epoch,uint32_t config,float diag[4],float target_deg){
    return yaw_hold(context,now_ms,dt,travel_rpm,valid,yaw_deg,rate_deg_s,boot,epoch,config,diag,&target_deg);
}
// diag[0]=active [1]=measured_rpm [2]=correction_rpm
float rc_yaw_spin(void *context,float dt,float reference_rpm,float slowest_rpm,uint32_t valid,float rate_deg_s,float diag[3]){
    auto &y=*static_cast<RcYawFeedback*>(context);
    const float out=step_spin_rate(y.config,&y.spin,dt,reference_rpm,slowest_rpm,make_pose(valid,0,rate_deg_s,0,0,0),current_sign(y));
    diag[0]=y.spin.active;diag[1]=y.spin.measured_rpm;diag[2]=y.spin.correction_rpm;
    return out;
}

}
