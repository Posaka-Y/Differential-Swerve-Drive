#include "control/drive_rc.h"
#include <math.h>
#include <string.h>
static uint32_t u32(const uint8_t *d){return (uint32_t)d[0]|(uint32_t)d[1]<<8|(uint32_t)d[2]<<16|(uint32_t)d[3]<<24;}
static uint64_t u64(const uint8_t *d){return (uint64_t)u32(d)|(uint64_t)u32(d+4)<<32;}
static int32_t i32(const uint8_t *d){return (int32_t)u32(d);}
float drive_rc_alignment_scale(float error_deg){
    if(!isfinite(error_deg))return 0;
    if(error_deg>1080||error_deg<-1080)return 0;
    float e=error_deg;while(e>180)e-=360;while(e<-180)e+=360;
    if(e<0)e=-e;
    if(e>=90)return 0;
    /* cos(x) Taylor to x^8 (no libm in -nostdlib builds); error <3e-5 on [0,90deg]. */
    float x=e*0.01745329252f,x2=x*x;
    float c=1-x2*(0.5f-x2*(1.0f/24-x2*(1.0f/720-x2*(1.0f/40320))));
    return c<0?0:(c>1?1:c);
}
void drive_rc_init(drive_rc_t *s,uint64_t boot){*s=(drive_rc_t){.node_boot=boot};}
/* Ranges are the accepted span, not clamps: an out-of-range write is refused so
 * the host never believes a value it did not get. Upper limits on rates and
 * accelerations stay at the dev12 RC image values (no wider envelope). */
static const float kParamRange[DRIVE_RC_PARAM_COUNT][2]={
    [DRIVE_RC_P_ANGLE_KP]={0,10},[DRIVE_RC_P_MOVING_ANGLE_KP]={0,10},
    [DRIVE_RC_P_STEER_RATE_KP]={0,500},[DRIVE_RC_P_STEER_RATE_KI]={0,500},
    [DRIVE_RC_P_STEER_ACCEL_FF]={0,10},[DRIVE_RC_P_STEER_BRAKE_FF]={0,10},
    [DRIVE_RC_P_STEER_BRAKE_KP_MULT]={1,4},[DRIVE_RC_P_STEER_FAST_RATE_KP_MULT]={.25f,4},
    [DRIVE_RC_P_STEER_BACKCALC_GAIN]={0,20},[DRIVE_RC_P_STEER_FRICTION_FF]={0,1000},
    [DRIVE_RC_P_STEER_MAX_RPM]={5,90},[DRIVE_RC_P_STEER_ACCEL_RPM_S]={10,480},
    [DRIVE_RC_P_WHEEL_ACCEL_RPM_S]={50,2000},[DRIVE_RC_P_DRIVE_INTEGRAL_LIMIT]={0,2400},
    [DRIVE_RC_P_DRIVE_COULOMB_FF]={0,1000},[DRIVE_RC_P_DRIVE_COULOMB_SOFTSIGN_RPM]={.5f,50},
    [DRIVE_RC_P_DRIVE_VISCOUS_FF]={0,20},[DRIVE_RC_P_DRIVE_ACCEL_FF]={0,10},
    [DRIVE_RC_P_DRIVE_ONSET_CLAMP]={0,2400},[DRIVE_RC_P_DRIVE_STUCK_KI_MULT]={1,20},
    [DRIVE_RC_P_DRIVE_KP_LOW]={0,500},[DRIVE_RC_P_DRIVE_KP_HIGH]={0,500},
    [DRIVE_RC_P_DRIVE_KI_LOW]={0,500},[DRIVE_RC_P_DRIVE_KI_HIGH]={0,500},
    [DRIVE_RC_P_DRIVE_GAIN_BLEND_RPM]={1,300},[DRIVE_RC_P_DRIVE_BACKCALC_GAIN]={0,20},
};
bool drive_rc_param_range(uint16_t id,float *min,float *max){
    if(!id||id>=DRIVE_RC_PARAM_COUNT)return false;
    *min=kParamRange[id][0];*max=kParamRange[id][1];return true;
}
static bool has(const drive_rc_params_t *p,unsigned id){return p&&(p->set_mask>>id&1u);}
static float param_or(const drive_rc_params_t *p,unsigned id,float fallback){return has(p,id)?p->value[id]:fallback;}
static void put32(uint8_t *d,uint32_t v){d[0]=(uint8_t)v;d[1]=(uint8_t)(v>>8);d[2]=(uint8_t)(v>>16);d[3]=(uint8_t)(v>>24);}
static uint32_t fbits(float v){uint32_t b;memcpy(&b,&v,4);return b;}
uint32_t drive_rc_param_digest(const drive_rc_params_t *p){
    uint32_t h=2166136261u;
    for(unsigned id=1;id<DRIVE_RC_PARAM_COUNT;++id){
        if(!has(p,id))continue;
        uint8_t b[6]={(uint8_t)id,(uint8_t)(id>>8)};put32(b+2,fbits(p->value[id]));
        for(unsigned i=0;i<6;++i){h^=b[i];h*=16777619u;}
    }
    return h;
}
static unsigned param_count(const drive_rc_params_t *p){unsigned n=0;for(uint32_t m=p->set_mask;m;m&=m-1)++n;return n;}
bool drive_rc_param_frame(drive_rc_t *s,const drive_closed_t *c,const uint8_t d[32],uint8_t ack[32]){
    if(u32(d+28)!=DRIVE_RC_PARAM_MAGIC)return false;
    uint32_t seq=u32(d+8);uint16_t id=(uint16_t)(d[12]|d[13]<<8);float value;memcpy(&value,d+16,4);
    uint8_t status=DRIVE_RC_PARAM_OK;
    if(u64(d)!=s->node_boot||!seq||d[14]||d[15]||u32(d+20)||u32(d+24))status=DRIVE_RC_PARAM_BAD_FRAME;
    else if(id&&(s->prepared||s->permitted||c->active))status=DRIVE_RC_PARAM_BUSY;
    else if(id==DRIVE_RC_PARAM_CLEAR)s->params.set_mask=0;
    else if(id){
        float lo,hi;
        if(!drive_rc_param_range(id,&lo,&hi))status=DRIVE_RC_PARAM_UNKNOWN;
        else if(!isfinite(value)||value<lo||value>hi)status=DRIVE_RC_PARAM_RANGE;
        else{s->params.value[id]=value;s->params.set_mask|=1u<<id;}
    }
    memset(ack,0,32);
    for(unsigned i=0;i<8;++i)ack[i]=(uint8_t)(s->node_boot>>(8*i));
    put32(ack+8,seq);ack[12]=(uint8_t)id;ack[13]=(uint8_t)(id>>8);ack[14]=status;
    ack[15]=(uint8_t)param_count(&s->params);
    put32(ack+16,id&&id<DRIVE_RC_PARAM_COUNT&&has(&s->params,id)?fbits(s->params.value[id]):0x7fc00000u);
    put32(ack+20,drive_rc_param_digest(&s->params));put32(ack+28,DRIVE_RC_PARAM_ACK_MAGIC);
    return true;
}
void drive_rc_stop(drive_rc_t *s,drive_closed_t *c,uint8_t reason){
    s->prepared=s->permitted=s->pending=s->committed=false;s->reason=reason;
    drive_closed_stop(c,reason);
}
static bool session(const drive_rc_t *s,const uint8_t *d){return u64(d)==s->central_boot&&u64(d+8)==s->epoch;}
void drive_rc_configure(drive_closed_t *c){drive_rc_configure_params(c,0);}
void drive_rc_configure_params(drive_closed_t *c,const drive_rc_params_t *p){
    drive_closed_init(c);
    /* dev12 high response: unit ramps are final hard guards at 2x the host
     * profile (host: steer 270deg/s=45rpm, 1440deg/s2=240rpm/s, wheel 1000rpm/s). */
    c->controller.config.wheel_accel_rpm_per_s=2000;
    /* dev8: drive disturbance rejection has its own integral budget. */
    c->controller.config.drive_mode_integral_limit=2400;
    c->controller.config.steer_max_rpm=90;c->controller.config.steer_accel_rpm_per_s=480;
    /* dev11 ground drive FF (dev10 ground r01: wheel stuck 1-2s at 15-66rpm
     * targets; ID1/3 break away near 1300raw, roll ~1800raw at 100rpm, floating
     * kinetic ~200raw). FF supplies ~40-50% of the ground need from the target
     * and the stuck Ki boost builds breakaway fast; PI covers the rest. Sized
     * by tests/drive_ff_sim_test.c to bound free-wheel (floating) overshoot. */
#ifdef RC_DRIVE_COULOMB_FF
    c->controller.config.drive_coulomb_ff_current=RC_DRIVE_COULOMB_FF;
#else
    c->controller.config.drive_coulomb_ff_current=600;
#endif
    c->controller.config.drive_coulomb_ff_softsign_mode_rpm=3;
    c->controller.config.drive_viscous_ff_current_per_mode_rpm=6;
    c->controller.config.drive_accel_ff_current_per_mode_rpm_per_s=2;
    /* Floating-bench 400raw onset clamp stripped the ground breakaway charge and
     * re-stuck the wheel (r01 ID3 t3.71->3.81: I 652->419). */
    c->controller.config.drive_onset_integral_clamp_current=1200;
    c->controller.config.drive_stuck_ki_multiplier=8;
    unit_controller_t *controller = &c->controller;
    unit_controller_config_t *config = &controller->config;
    float fast_kp = 1.0f;
    bool steer_schedule = false;
#ifdef SIMSYNC_ANGLE_KP
    config->angle_kp_rpm_per_deg = SIMSYNC_ANGLE_KP;
    config->moving_angle_kp_rpm_per_deg = SIMSYNC_MOVING_ANGLE_KP;
    config->steer_mode_kp = SIMSYNC_RATE_KP;
    config->steer_mode_ki = SIMSYNC_RATE_KI;
#ifdef SIMSYNC_ACCEL_FF
    config->steer_accel_ff_current_per_mode_rpm_per_s = SIMSYNC_ACCEL_FF;
#endif
    config->steer_decel_ff_current_per_mode_rpm_per_s = SIMSYNC_BRAKE_FF;
    config->steer_brake_kp_multiplier = SIMSYNC_BRAKE_KP_MULTIPLIER;
    fast_kp = SIMSYNC_FAST_RATE_KP_MULTIPLIER;
    steer_schedule = true;
#endif
    if (p && p->set_mask) {
        config->angle_kp_rpm_per_deg = param_or(p, DRIVE_RC_P_ANGLE_KP, config->angle_kp_rpm_per_deg);
        config->moving_angle_kp_rpm_per_deg = param_or(p, DRIVE_RC_P_MOVING_ANGLE_KP, config->moving_angle_kp_rpm_per_deg);
        config->steer_mode_kp = param_or(p, DRIVE_RC_P_STEER_RATE_KP, config->steer_mode_kp);
        config->steer_mode_ki = param_or(p, DRIVE_RC_P_STEER_RATE_KI, config->steer_mode_ki);
        config->steer_accel_ff_current_per_mode_rpm_per_s =
            param_or(p, DRIVE_RC_P_STEER_ACCEL_FF, config->steer_accel_ff_current_per_mode_rpm_per_s);
        config->steer_decel_ff_current_per_mode_rpm_per_s =
            param_or(p, DRIVE_RC_P_STEER_BRAKE_FF, config->steer_decel_ff_current_per_mode_rpm_per_s);
        config->steer_brake_kp_multiplier = param_or(p, DRIVE_RC_P_STEER_BRAKE_KP_MULT, config->steer_brake_kp_multiplier);
        fast_kp = param_or(p, DRIVE_RC_P_STEER_FAST_RATE_KP_MULT, fast_kp);
        config->steer_mode_backcalc_gain = param_or(p, DRIVE_RC_P_STEER_BACKCALC_GAIN, config->steer_mode_backcalc_gain);
        config->steer_friction_ff_current = param_or(p, DRIVE_RC_P_STEER_FRICTION_FF, config->steer_friction_ff_current);
        config->steer_max_rpm = param_or(p, DRIVE_RC_P_STEER_MAX_RPM, config->steer_max_rpm);
        config->steer_accel_rpm_per_s = param_or(p, DRIVE_RC_P_STEER_ACCEL_RPM_S, config->steer_accel_rpm_per_s);
        config->wheel_accel_rpm_per_s = param_or(p, DRIVE_RC_P_WHEEL_ACCEL_RPM_S, config->wheel_accel_rpm_per_s);
        config->drive_mode_integral_limit = param_or(p, DRIVE_RC_P_DRIVE_INTEGRAL_LIMIT, config->drive_mode_integral_limit);
        config->drive_coulomb_ff_current = param_or(p, DRIVE_RC_P_DRIVE_COULOMB_FF, config->drive_coulomb_ff_current);
        config->drive_coulomb_ff_softsign_mode_rpm =
            param_or(p, DRIVE_RC_P_DRIVE_COULOMB_SOFTSIGN_RPM, config->drive_coulomb_ff_softsign_mode_rpm);
        config->drive_viscous_ff_current_per_mode_rpm =
            param_or(p, DRIVE_RC_P_DRIVE_VISCOUS_FF, config->drive_viscous_ff_current_per_mode_rpm);
        config->drive_accel_ff_current_per_mode_rpm_per_s =
            param_or(p, DRIVE_RC_P_DRIVE_ACCEL_FF, config->drive_accel_ff_current_per_mode_rpm_per_s);
        config->drive_onset_integral_clamp_current =
            param_or(p, DRIVE_RC_P_DRIVE_ONSET_CLAMP, config->drive_onset_integral_clamp_current);
        config->drive_stuck_ki_multiplier = param_or(p, DRIVE_RC_P_DRIVE_STUCK_KI_MULT, config->drive_stuck_ki_multiplier);
        config->drive_mode_backcalc_gain = param_or(p, DRIVE_RC_P_DRIVE_BACKCALC_GAIN, config->drive_mode_backcalc_gain);
        steer_schedule = steer_schedule || (p->set_mask & ((1u << (DRIVE_RC_P_STEER_BACKCALC_GAIN + 1)) - 2u));
    }
    if (steer_schedule) {
        unit_controller_set_uniform_steer_gain_schedule(controller);
        for (uint8_t knot = 1; knot < UNIT_STEER_GAIN_KNOT_COUNT; ++knot) {
            unit_controller_set_steer_gain_knot(controller, knot,
                config->steer_mode_kp * fast_kp,
                config->steer_mode_ki, config->steer_accel_ff_current_per_mode_rpm_per_s,
                config->steer_decel_ff_current_per_mode_rpm_per_s, config->steer_mode_backcalc_gain);
        }
        unit_controller_set_uniform_steer_brake_kp_schedule(controller);
        unit_controller_reset(controller);
    }
}
bool drive_rc_prepare(drive_rc_t *s,drive_closed_t *c,const uint8_t d[32],uint32_t now){
    uint64_t host=u64(d),epoch=u64(d+8);uint32_t req=u32(d+24);
    if(!host||!epoch||u64(d+16)!=s->node_boot||!req||u32(d+28)||s->permitted)return false;
    if(host<s->central_boot||(host==s->central_boot&&epoch<s->epoch))return false;
    if(host==s->central_boot&&epoch==s->epoch)
        return s->prepared&&req==s->request; /* duplicate never extends timeout */
    drive_rc_configure_params(c,&s->params);
    uint64_t boot=s->node_boot;drive_rc_params_t params=s->params;
    *s=(drive_rc_t){.node_boot=boot,.central_boot=host,.epoch=epoch,.request=req,
                    .prepared=true,.prepared_at=now,.params=params};return true;
}
bool drive_rc_stage(drive_rc_t *s,const uint8_t d[48],uint32_t now){
    if(!s->prepared||!session(s,d))return false;
    uint32_t seq=u32(d+16),duration=u32(d+20);
    if(!seq||seq<=s->staged_sequence||seq<=s->applied_sequence||duration<5000||duration>20000)return false;
    if(i32(d+24)<-36000000||i32(d+24)>36000000||
       i32(d+28)<-540000||i32(d+28)>540000||i32(d+32)<-2880000||i32(d+32)>2880000||
       i32(d+36)<-1400000||i32(d+36)>1400000||i32(d+40)<-2000000||i32(d+40)>2000000||u32(d+44))return false;
    /* dev12 bounds = 2x the high-response host profile (270deg/s, 1440deg/s2,
     * 1000rpm/s) so the wire check never trips on a valid trajectory. */
    memcpy(s->staged,d,48);s->pending=true;s->staged_sequence=seq;s->staged_at=now;return true;
}
bool drive_rc_commit(drive_rc_t *s,drive_closed_t *c,const uint8_t d[24],uint32_t now){
    if(!s->prepared||!session(s,d))return false;
    uint32_t seq=u32(d+16);
    if(!seq||seq<=s->applied_sequence)return false;
    /* Streaming bench (dev6): a COMMIT whose TRAJECTORY was lost or is stale is
     * ignored, not fatal. The active segment stays clamped at its end (DATA_MODEL_V2
     * hold), and only the 50ms COMMIT lease in drive_rc_step stops output. */
    if(!s->pending||seq!=s->staged_sequence||now-s->staged_at>=20)return false;
    memcpy(s->active,s->staged,48);s->pending=false;s->committed=true;
    s->applied_sequence=seq;s->committed_at=now;c->sequence=seq;return true;
}
bool drive_rc_permission(drive_rc_t *s,const uint8_t d[32],uint32_t now,const drive_jog_inputs_t *in){
    if(!s->prepared||!session(s,d)||u64(d+16)!=s->node_boot||u32(d+24)!=s->request||u32(d+28)!=1)return false;
    if(s->permitted)return false;
    if(now-s->prepared_at>=2000||!s->committed||now-s->committed_at>=50||!in->sensors||!in->bus_ok||
       in->rpm1<-19||in->rpm1>19||in->rpm2<-19||in->rpm2>19)return false;
    if(i32(s->active+28)||i32(s->active+32)||i32(s->active+36)||i32(s->active+40))return false;
    float actual=(float)in->angle_counts*360000.0f/4096.0f;
    if(fabsf(actual-(float)i32(s->active+24))>500)return false;
    s->permitted=true;s->reason=JOG_ACTIVE;return true;
}
void drive_rc_step(drive_rc_t *s,drive_closed_t *c,uint32_t now,uint32_t period,
                   const drive_jog_inputs_t *in,int16_t *m1,int16_t *m2){
    *m1=*m2=0;
    if(!s->prepared)return;
    if(!s->permitted){if(now-s->prepared_at>=2000)drive_rc_stop(s,c,JOG_LINK);return;}
    uint8_t reason=0;
    if(!s->committed||now-s->committed_at>=50)reason=JOG_LINK;
    else if(!in->sensors)reason=JOG_SENSOR;
    else if(!in->bus_ok)reason=JOG_BUS;
    else if(!period||period>5)reason=JOG_TIMING;
    else if(in->rpm1<=-10000||in->rpm1>=10000||in->rpm2<=-10000||in->rpm2>=10000)reason=JOG_SPEED;
    if(reason){drive_rc_stop(s,c,reason);return;}
    if(!c->active){unit_controller_reset(&c->controller);c->active=true;c->used=true;}
    float t=(float)(now-s->committed_at)*.001f;
    float duration=(float)u32(s->active+20)*.000001f;if(t>duration)t=duration;
    float steer=((float)i32(s->active+24)+(float)i32(s->active+28)*t+.5f*(float)i32(s->active+32)*t*t)*.001f;
    float rate=t<duration?((float)i32(s->active+28)+(float)i32(s->active+32)*t)*.001f:0;
    float wheel=((float)i32(s->active+36)+(float)i32(s->active+40)*t)*.001f;
    unit_measurement_t measurement={.steer_deg=(float)in->angle_counts*360.0f/4096.0f,
        .motor1_rpm=(float)in->rpm1/19.0f,.motor2_rpm=(float)in->rpm2/19.0f};
    if(fabsf(steer-measurement.steer_deg)>120){drive_rc_stop(s,c,JOG_ANGLE);return;}
    /* Cosine compensation: drive only the wheel-speed component along the
     * direction the wheel actually points. Continuous, so steering and travel
     * can run together; a hard 15deg cut made one unit stop and be dragged. */
    wheel*=drive_rc_alignment_scale(steer-measurement.steer_deg);
    if(!isfinite(steer)||!isfinite(wheel)||fabsf(wheel)>1406){drive_rc_stop(s,c,JOG_SPEED);return;}
    c->steer_reference_deg=steer;c->wheel_accel_reference=0;
    const drive_rc_params_t *p=&s->params;
    float blend=fminf(fabsf(wheel)/param_or(p,DRIVE_RC_P_DRIVE_GAIN_BLEND_RPM,30),1);
    float kp_low=param_or(p,DRIVE_RC_P_DRIVE_KP_LOW,90),kp_high=param_or(p,DRIVE_RC_P_DRIVE_KP_HIGH,60);
    float ki_low=param_or(p,DRIVE_RC_P_DRIVE_KI_LOW,100),ki_high=param_or(p,DRIVE_RC_P_DRIVE_KI_HIGH,50);
    c->controller.config.drive_mode_kp=kp_low+(kp_high-kp_low)*blend;
    c->controller.config.drive_mode_ki=ki_low+(ki_high-ki_low)*blend;
    unit_controller_set_target(&c->controller,wheel,steer);
    unit_controller_set_steer_rate_ff_rpm(&c->controller,rate/6);
    unit_controller_set_steer_accel_ff_rpm_per_s(&c->controller,t<duration?(float)i32(s->active+32)/6000:0);
    unit_controller_update(&c->controller,&measurement,(float)period*.001f,&c->output);
    if(!isfinite(c->output.angle_error_deg)){drive_rc_stop(s,c,JOG_ANGLE);return;}
    *m1=c->output.motor1_current;*m2=c->output.motor2_current;
}
