/* Single finite, supported Z test. Command origin is sampled immediately
 * before enable, never from CAD or an earlier boot. No open-ended motion. */
#include "platform/odom_update.h"
#include "platform/upper_f405.h"
#include "platform/upper_z_probe.h"
#include "arm_homing.h"
#include "z_lift.h"
#include <math.h>
#include <string.h>

__attribute__((used,section(".update_marker"))) const uint8_t marker[16]=UPDATE_MARKER;
enum { IDLE, READY, ARMED, ACTIVE, DONE, ABORTED, REJECTED, STOP_UNKNOWN };
enum { NORMAL, LIMIT_OR_CAN, PROFILE, STATIONARY, ENABLE, FEEDBACK, SPEED,
       DISTANCE, LOAD, HEAT, LINK, CANCEL, PERIOD, WRONG_ORIGIN, PINNED, REVERSED };
enum { N=120, INTERVAL=4000 };
static z_bus_t bus;
static HomeEncoder enc;
static uint32_t state, reason, seq, challenge, session, completed, start_pos, last_pos;
static uint64_t until, started, next_tick;
static uint32_t max_dt, worst_position, worst_speed, worst_effort;
static uint8_t last[8],initial[8];
enum { BASELINE_TICKS=15, STEP_TICKS=125, TORQUE_TICKS=BASELINE_TICKS+5*STEP_TICKS };
static int16_t trace[LIFT_TICKS][4];
static ZLift lift;
static uint32_t stage_samples[3], stage_peak[3], stage_torque_peak[3];
static bool lift_trial;
static unsigned delta;
static bool enabled_sample, torque_trial;

/* A 5-count change is only 1.5 micrometres. Freeze the request as soon
 * as a trend appears. Confirmation is encoder travel, not proof of lift. */
enum { MOTION_COUNTS=34, CONFIRM_TICKS=3, FOLLOW_TICKS=50 };
static unsigned frozen_torque, confirmed_ticks, motion_at;

static unsigned stage_torque(unsigned tick)
{
    const unsigned stages[]={50,100,140,170,200};
    if (tick<BASELINE_TICKS || tick>=TORQUE_TICKS) return 0;
    if (frozen_torque) return frozen_torque;
    return stages[(tick-BASELINE_TICKS)/STEP_TICKS];
}

static uint16_t position(const uint8_t d[8]) { return ((unsigned)d[1]<<8)|d[2]; }
static unsigned velocity(const uint8_t d[8]) { return ((unsigned)d[3]<<4)|(d[4]>>4); }
static unsigned torque(const uint8_t d[8]) { return ((d[4]&15U)<<8)|d[5]; }
static uint32_t raw(float f) { uint32_t bits; memcpy(&bits,&f,4); return bits; }
static unsigned mag(int x) { return x<0 ? (unsigned)-x : (unsigned)x; }
static float signed_value(unsigned x,float peak) { return ((float)x*2.0f/4095.0f-1)*peak; }
static bool clear_z(void) { return !(upper.raw_high&12) && !upper.uplink_failed && z_input_ok(); }

static bool stationary(const uint8_t d[8])
{
    return d[0]==2 && position(d)>1024 && position(d)<64511 &&
           fabsf(signed_value(velocity(d),bus.vmax))<.09f &&
           fabsf(signed_value(torque(d),bus.tmax))<.10f &&
           d[6]>=1 && d[6]<55 && d[7]>=1 && d[7]<55;
}

static unsigned probe(bool allow_trial_timeout)
{
    if (!clear_z()) return LIMIT_OR_CAN;
    if (!z_read_profile(&bus) || bus.mode!=1 ||
        ((bus.timeout<120 || bus.timeout>2000) && !(allow_trial_timeout && !bus.timeout)) ||
        !(bus.pmax>=2 && bus.pmax<=50 && bus.vmax>=2 && bus.vmax<=200 &&
          bus.tmax>=1 && bus.tmax<=30)) return PROFILE;
    uint8_t second[8];
    if (!z_poll_disabled(&bus,initial) || !stationary(initial)) return STATIONARY;
    uint64_t a=upper_time_us();
    while (upper_time_us()-a<25000) upper_service();
    if (!z_poll_disabled(&bus,second) || !stationary(second) ||
        mag((int)position(second)-position(initial))>4) return STATIONARY;
    memcpy(initial,second,8);
    if (!bus.timeout && (!clear_z() || !z_set_trial_timeout(&bus))) return PROFILE;
    return clear_z() ? NORMAL : LIMIT_OR_CAN;
}

static void finish(unsigned code)
{
    bool was_active=state==ACTIVE;
    state=ABORTED;
    reason=code;
    challenge=0;
    if (was_active) {
        if (!z_halt(&bus,last)) state=STOP_UNKNOWN;
        else if (!code) state=DONE;
    }
}

static unsigned check_feedback(uint64_t now)
{
    if (!clear_z()) return LIMIT_OR_CAN;
    if (last[0]!=0x12) {
        bus.feedback=(z_feedback_diagnostic_t){.kind=Z_DRIVE_STATUS,.detail=last[0],.esr=upper.motor_esr};
        memcpy(bus.feedback.data,last,8);
        return FEEDBACK;
    }
    if (last[6]>=55 || last[7]>=55 || !last[6] || !last[7]) return HEAT;
    if (lift_trial) return NORMAL;
    int dx=(int)position(last)-(int)start_pos;
    float v=signed_value(velocity(last),bus.vmax),t=signed_value(torque(last),bus.tmax);
    unsigned speed=(unsigned)(fabsf(v)*1000),effort=(unsigned)(fabsf(t)*1000);
    if (speed>worst_speed) worst_speed=speed;
    if (effort>worst_effort) worst_effort=effort;
    if (mag(dx)>worst_position) worst_position=mag(dx);
    last_pos=position(last);
    /* Increasing the measured Z height decreases the DM position. Reuse the four-count
     * stationary tolerance for detecting a reversal. */
    if (dx > 4) return REVERSED;
    if (torque_trial && completed<BASELINE_TICKS && dx < -4) return WRONG_ORIGIN;
    /* Include half a velocity count at the configured feedback scale. */
    if (fabsf(v)+bus.vmax/4095.f>.85f) return SPEED;
    if (fabsf(t)>.24f) return LOAD;
    if ((float)mag(dx)*2*bus.pmax/65535.f>.080f) return DISTANCE;
    if (!home_feedback(&enc,HOME_Z,1,2,bus.pmax,bus.vmax,last,(uint32_t)now)) {
        bus.feedback=(z_feedback_diagnostic_t){.kind=Z_ENCODER_REJECTED,
            .detail=enc.initialized ? (uint32_t)now-enc.stamp_us : 0,.esr=upper.motor_esr};
        memcpy(bus.feedback.data,last,8);
        return FEEDBACK;
    }
    return NORMAL;
}

static void start(void)
{
    if (!clear_z() || upper_time_us()>=until) { finish(LINK); return; }
    uint8_t d[8];
    if (!z_poll_disabled(&bus,d) || !stationary(d) ||
        mag((int)position(d)-position(initial))>4) { finish(WRONG_ORIGIN); return; }
    start_pos=last_pos=position(d);
    delta=(unsigned)(.060f*32767.5f/bus.pmax);
    if (!delta || delta>800 || start_pos<=delta || !clear_z()) {
        finish(PROFILE); return;
    }
    /* Stage a centred, zero-gain, zero-effort request while still disabled.
     * No torque permission is sent before the fresh local GO. */
    if (!z_sample(&bus,start_pos,false,d) || !stationary(d)) { finish(STATIONARY);return; }
    /* Both exchanges can block. Do not turn an expired arm lease into a
     * fresh run, or enable after a contact change or an origin shift. */
    if (mag((int)position(d)-(int)start_pos)>4) { finish(WRONG_ORIGIN); return; }
    if (!clear_z()) { finish(LIMIT_OR_CAN); return; }
    started=upper_time_us();
    if (started>=until) { finish(LINK); return; }
    next_tick=started+INTERVAL;
    until=started+85000;
    if (lift_trial && !z_travel_update(&lift.travel,start_pos,(uint32_t)started)) { finish(PROFILE); return; }
    state=ACTIVE;
    if (!z_enable(&bus,last)) { finish(ENABLE); return; }
    if (last[0]==0x12) {
        if (lift_trial && (mag((int)position(last)-(int)start_pos)>4 ||
            fabsf(signed_value(velocity(last),bus.vmax))>.09f ||
            fabsf(signed_value(torque(last),bus.tmax))>.10f)) { finish(ENABLE); return; }
        unsigned check=check_feedback(upper_time_us());
        if (check) { finish(check); return; }
        enabled_sample=true;
    } else if (!stationary(last)) finish(ENABLE);
}

static int offset(unsigned i)
{
    if (i<10 || i>=105) return 0;
    /* Smoothstep, 40 samples per ramp and no step at the turnaround. */
    if (i>=50 && i<65) return -(int)delta;
    unsigned k=i<50 ? i-9 : 104-i;
    return -(int)((delta*k*k*(120-2*k)+32000)/64000);
}

static void record_lift(uint64_t now, unsigned effort)
{
    int speed=(int)(signed_value(velocity(last),bus.vmax)*1000);
    int measured=(int)(signed_value(torque(last),bus.tmax)*1000);
    last_pos=position(last);
    unsigned stage=lift.stage;
    LiftResult result=lift_feedback(&lift,(uint16_t)last_pos,(uint32_t)now);
    unsigned distance=mag(lift.travel.up_counts);
    if (distance>worst_position) worst_position=distance;
    if (mag(speed)>worst_speed) worst_speed=mag(speed);
    if (mag(measured)>worst_effort) worst_effort=mag(measured);
    /* ZLFT stores the absolute 16-bit word, not a truncated signed delta. */
    trace[completed][0]=(int16_t)effort;
    trace[completed][1]=(int16_t)last_pos;
    trace[completed][2]=(int16_t)speed;
    trace[completed][3]=(int16_t)measured;
    ++completed;
    ++stage_samples[stage];
    if (mag(speed)>stage_peak[stage]) stage_peak[stage]=mag(speed);
    if (mag(measured)>stage_torque_peak[stage]) stage_torque_peak[stage]=mag(measured);
    if (mag(speed)>800) { finish(SPEED); return; }
    if (mag(measured)>900 || measured>100) { finish(LOAD); return; }
    switch (result) {
    case LIFT_SETTLED: finish(NORMAL); return;
    case LIFT_REVERSE: finish(REVERSED); return;
    case LIFT_SPEED: finish(SPEED); return;
    case LIFT_DISTANCE: finish(DISTANCE); return;
    case LIFT_STUCK: finish(PINNED); return;
    case LIFT_ENCODER: finish(FEEDBACK); return;
    case LIFT_RUN: break;
    }
    if (completed>=LIFT_TICKS) finish(PERIOD);
}

static void service(void)
{
    upper_service();
    uint64_t now=upper_time_us();
    if (state!=ACTIVE && state!=ARMED) return;
    if (!clear_z()) { finish(LIMIT_OR_CAN); return; }
    if (now>=until) { finish(LINK); return; }
    if (state!=ACTIVE || now<next_tick) return;
    uint64_t dt=now-(next_tick-INTERVAL);
    if (dt>max_dt) max_dt=dt;
    uint32_t deadline_us=lift_trial ? 5150000U : torque_trial ? 2650000U : 500000U;
    if (dt>5000 || now-started>deadline_us) { finish(PERIOD); return; }
    next_tick=now+INTERVAL;
    int target;
    bool received;
    if (lift_trial) {
        target=(int)(lift.effort*1000.f+.5f);
        received=z_lift_torque(&bus,(uint16_t)start_pos,(unsigned)target,last);
    } else if (torque_trial) {
        target=-(int)stage_torque(completed);
        received=z_upward_torque(&bus,(uint16_t)start_pos,(unsigned)-target,last);
    } else {
        target=offset(completed);
        received=z_sample(&bus,(uint16_t)((int)start_pos+target),true,last);
    }
    if (!received) { finish(FEEDBACK); return; }
    now=upper_time_us();
    if (!clear_z()) { finish(LIMIT_OR_CAN); return; }
    if (now>=until) { finish(LINK); return; }
    if (now-started>deadline_us) { finish(PERIOD); return; }
    if (!lift_trial && !enabled_sample && last[0]==2 && stationary(last) && completed<3) {
        ++completed;
        return;
    }
    enabled_sample=true;
    unsigned check=check_feedback(upper_time_us());
    if (check) { finish(check); return; }
    if (lift_trial) { record_lift(now,(unsigned)target); return; }
    trace[completed][0]=(int16_t)target;
    trace[completed][1]=(int16_t)((int)last_pos-(int)start_pos);
    trace[completed][2]=(int16_t)(signed_value(velocity(last),bus.vmax)*1000);
    trace[completed][3]=(int16_t)(signed_value(torque(last),bus.tmax)*1000);
    ++completed;
    if (torque_trial) {
        int up=(int)start_pos-(int)last_pos;
        if (up>=MOTION_COUNTS || (completed>=3 && up+trace[completed-3][1]>=10))
            frozen_torque=(unsigned)-target;
        confirmed_ticks=up>=MOTION_COUNTS ? confirmed_ticks+1 : 0;
        if (!motion_at && confirmed_ticks>=CONFIRM_TICKS) motion_at=completed;
        /* Keep the same stage briefly to distinguish drift from an initial step. */
        if (motion_at && completed-motion_at>=FOLLOW_TICKS) finish(NORMAL);
        else if (completed>=TORQUE_TICKS) finish(motion_at ? NORMAL : PINNED);
        return;
    }
    /* No measurable excursion by the end of the upward plateau. */
    if (completed==65 && worst_position<=4) { finish(PINNED); return; }
    if (completed>=N) finish(NORMAL);
}

static uint8_t queued_request[32];
static bool queued;

void z_poll_uplink(void)
{
    if (!queued) queued=upper_receive(queued_request);
}

static void command(const uint8_t req[32])
{
    uint32_t token,arg;
    memcpy(&token,req+4,4);
    memcpy(&arg,req+8,4);
    if (!token || memcmp(req+28,"UPD1",4) || memcmp(req+12,ODOM_UID,12)) return;
    uint64_t now=upper_time_us();
    bool valid=!memcmp(req+24,"ZP01",4);
    if (valid && !memcmp(req,"ZOFF",4)) {
        if (state==ACTIVE || state==ARMED || state==READY) finish(CANCEL);
        return;
    }
    if (state==ACTIVE) {
        if (valid && !memcmp(req,"ZKEY",4)) {
            if (token!=challenge || arg!=seq+1 || arg>=(lift_trial ? 240U : torque_trial ? 130U : 60U) || now>=until) {
                finish(LINK);
                return;
            }
            seq=arg;
            until=now+85000;
        }
        return;
    }
    if (update_boot_request(req,ODOM_UID)) {
        if (state!=STOP_UNKNOWN) odom_reset();
        return;
    }
    if (valid && !memcmp(req,"ZGO!",4)) {
        if (state==ARMED && token==session && challenge && arg==challenge) start();
        return;
    }
    uint32_t w[5]={0};
    uint8_t resp[35]={0};
    if (valid && !memcmp(req,"ZKTR",4) && state==IDLE && arg==0) {
        /* A mapping-only session cannot transition into an armed test. */
        state=ABORTED;
        reason=PROFILE;
        if (!clear_z() || !z_read_mapping(&bus,w)) memset(w,0,sizeof(w));
    } else if (valid && !memcmp(req,"ZPRE",4)) {
        bool trial_timeout=state==IDLE && arg==1;
        if (trial_timeout || ((state==IDLE || state==READY || state==REJECTED) && !arg)) {
            reason=probe(trial_timeout);
            state=reason ? REJECTED : READY;
        }
        w[0]=state; w[1]=reason; w[2]=bus.mode; w[3]=bus.timeout; w[4]=bus.replies;
    } else if (valid && !memcmp(req,"ZMAP",4)) {
        w[0]=raw(bus.pmax); w[1]=raw(bus.vmax); w[2]=raw(bus.tmax);
        memcpy(w+3,initial,8);
    } else if (valid && !memcmp(req,"ZARM",4) && (arg==1 || arg==2 || arg==3 || arg==4)) {
        if (state==READY) {
            torque_trial=arg==2;
            lift_trial=arg==3 || arg==4;
            lift.sweep=arg==4;
            reason=probe(false);
            if (!reason && (torque_trial || lift_trial) && (bus.pmax!=12.5f || bus.vmax!=200.f || bus.tmax!=10.f))
                reason=PROFILE;
            if (lift_trial && bus.timeout!=500) reason=PROFILE;
            if (reason) state=REJECTED;
            else {
                state=ARMED;
                session=token;
                challenge=((uint32_t)upper_time_us()^token^0x1202a7U)|1;
                until=upper_time_us()+450000;
                w[0]=challenge;
                w[3]=arg;
            }
        }
        w[1]=state;w[2]=reason;
    } else if (valid && !memcmp(req,"ZOBS",4)) {
        w[0]=state;w[1]=reason;w[2]=completed;w[3]=seq;
        w[4]=bus.disabled|(bus.halt_attempts<<8)|(bus.faults<<16);
    } else if (valid && !memcmp(req,"ZLOG",4)) {
        w[0]=start_pos;w[1]=last_pos;w[2]=worst_position;
        w[3]=worst_speed|(worst_effort<<16);w[4]=max_dt;
    } else if (valid && !memcmp(req,"ZEND",4)) {
        memcpy(w,last,8); w[2]=bus.replies; w[3]=upper.motor_esr; w[4]=upper.overrun;
    } else if (valid && !memcmp(req,"ZERR",4)) {
        w[0]=bus.feedback.kind; w[1]=bus.feedback.detail; w[2]=bus.feedback.esr;
        memcpy(w+3,bus.feedback.data,8);
    } else if (valid && !memcmp(req,"ZSEG",4) && lift.sweep && arg<3) {
        w[0]=arg; w[1]=stage_samples[arg]; w[2]=stage_peak[arg]; w[3]=stage_torque_peak[arg];
        w[4]=lift.stage;
    } else if (valid && !memcmp(req,"ZLFT",4) && lift_trial && arg<LIFT_TICKS && !(arg&1)) {
        w[0]=arg; memcpy(w+1,&trace[arg],16);
    } else if (valid && !memcmp(req,"ZTQT",4) && torque_trial && arg<TORQUE_TICKS && !(arg&1)) {
        w[0]=arg; memcpy(w+1,&trace[arg],16);
    } else if (valid && !memcmp(req,"ZTRC",4) && !torque_trial && !lift_trial && arg<N && !(arg&1)) {
        w[0]=arg; memcpy(w+1,&trace[arg],16);
    } else if (!memcmp(req,"PING",4)) {
        w[0]=upper.tag;w[1]=upper.ms;memcpy(w+2,ODOM_UID,12);
    } else if (!memcmp(req,"STAT",4)) {
        w[0]=upper.ms;w[1]=upper.motor_rx;w[2]=upper.motor_esr;w[3]=upper.overrun;
        w[4]=upper.used|(upper.raw_high<<8)|(upper.stable_high<<16);
    } else if (!memcmp(req,"DIAG",4)) {
        w[0]=upper.uplink_esr;w[1]=upper.uplink_overrun;w[2]=upper.uplink_failed;
        w[3]=upper.ignored;w[4]=bus.faults;
    } else if (!memcmp(req,"SLOT",4) && arg<upper.used && arg<UPPER_SLOTS) {
        const upper_slot_t *s=&slots[arg];
        w[0]=s->id|(s->dlc<<16); w[1]=s->count; w[2]=s->ms;
        memcpy(w+3,s->data,8);
    } else return;
    memcpy(resp,"UMN1",4);memcpy(resp+4,req+4,4);memcpy(resp+8,req,4);
    memcpy(resp+12,w,20);
    upper_reply(resp);
}

int main(void)
{
    upper_hw_init();
    for (;;) {
        service();
        z_poll_uplink();
        if (queued) {
            uint8_t req[32];
            memcpy(req,queued_request,sizeof(req));
            queued=false;
            command(req);
        }
    }
}
