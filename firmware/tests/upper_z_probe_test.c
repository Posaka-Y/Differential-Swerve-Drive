/* Host-only: exercise the actual command and service paths with fake time and I/O. */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include "platform/odom_update.h"
#undef ODOM_UID
static const uint8_t test_uid[12]={1};
#define ODOM_UID test_uid
#define main probe_embedded_main
#include "../src/upper_z_probe_main.c"
#undef main

volatile upper_diag_t upper;
upper_slot_t slots[UPPER_SLOTS];
static uint64_t clock_us;
static unsigned enables, stops, samples, delay, limit, shift;
static bool pinned, reverse_motion;
static bool bad_enable, bad_sample, bad_stop, bad_input, bad_profile;
static bool report_disabled;
static float test_vmax=30;
static unsigned test_velocity=2048;
static unsigned test_timeout=500, timeout_writes;
static bool bad_timeout_write;
void upper_hw_init(void) {}
uint64_t upper_time_us(void) { return clock_us; }
void upper_service(void) { clock_us++; }
static unsigned injected;
bool upper_receive(uint8_t p[32])
{
    if (!injected) return false;
    memset(p,0,32);
    p[0]=(uint8_t)injected--;
    return true;
}
static uint8_t answer[32];
static bool pending;
void upper_reply(uint8_t p[35]) { memcpy(answer,p,32); pending=true; }
bool update_boot_request(const uint8_t p[32],const uint8_t uid[12])
{ (void)p; (void)uid; return false; }
_Noreturn void odom_reset(void) { abort(); }
bool z_input_ok(void) { return !bad_input; }
bool z_read_mapping(z_bus_t *b,uint32_t values[5])
{
    (void)b;
    values[0]=raw(.38f);
    return true;
}
bool z_read_profile(z_bus_t *b)
{
    b->mode=1; b->timeout=test_timeout; b->pmax=12.5f; b->vmax=test_vmax; b->tmax=10;
    return !bad_profile;
}
bool z_set_trial_timeout(z_bus_t *b)
{
    ++timeout_writes;
    assert(!b->timeout && !enables);
    if (bad_timeout_write) return false;
    b->timeout=test_timeout=500;
    return true;
}
static void reply(uint8_t *d,bool on,unsigned pos)
{
    uint8_t data[8]={on?0x12:2,pos>>8,pos,test_velocity>>4,(test_velocity<<4)|8,0,30,30};
    memcpy(d,data,8);
}
bool z_poll_disabled(z_bus_t *b,uint8_t d[8])
{ (void)b; reply(d,false,32000); return true; }
bool z_enable(z_bus_t *b,uint8_t d[8])
{ (void)b; ++enables; reply(d,true,32000); return !bad_enable; }
bool z_sample(z_bus_t *b,uint16_t p,bool on,uint8_t d[8])
{
    if (on) ++samples;
    clock_us+=delay;
    upper.raw_high|=limit;
    reply(d,on && !report_disabled,pinned ? 32000 : reverse_motion ? 64000U-p : p+shift);
    if (bad_sample) b->feedback=(z_feedback_diagnostic_t){.kind=Z_RX_TIMEOUT,.detail=1};
    return !bad_sample;
}
static unsigned breakaway=170;
bool z_upward_torque(z_bus_t *b,uint16_t p,unsigned effort,uint8_t d[8])
{
    (void)b;
    assert(p==32000 && effort<=200);
    ++samples;
    unsigned travel=effort>=breakaway ? 34 : 0;
    if (effort==140 && samples==389) travel=5;
    if (breakaway==169 && samples>=390) travel=34;
    reply(d,true,p-travel);
    return true;
}

static float height_mm, speed_mm_s;
static unsigned peak_lift_mnm;
static bool jam, wrong_way;
bool z_lift_torque(z_bus_t *b,uint16_t p,unsigned effort,uint8_t d[8])
{
    (void)b;
    assert(effort<=850);
    if (effort>peak_lift_mnm) peak_lift_mnm=effort;
    ++samples;
    float applied=-signed_value(z_torque_code(effort),10.f);
    for (unsigned sub=0;sub<4;++sub) {
        float damping=LIFT_KD_CODE*5.f/4095*(speed_mm_s/15.279f+200.f/4095);
        float force=(applied-damping)*.9f/.015279f-3.751846f*9.80665f-.006f*speed_mm_s;
        speed_mm_s=fmaxf(0,speed_mm_s+force/3.751846f);
        if (!jam) height_mm+=.001f*speed_mm_s;
    }
    int travel=(int)lroundf(height_mm*3348.16446f);
    reply(d,true,(uint16_t)(wrong_way ? p+travel : p-travel));
    return true;
}

bool z_halt(z_bus_t *b,uint8_t d[8])
{ ++stops; ++b->halt_attempts; reply(d,false,32000); b->disabled=!bad_stop; return !bad_stop; }

#ifdef Z_HOST_BRIDGE
void test_reset(void)
{
    bus=(z_bus_t){0};
    enc=(HomeEncoder){0};
    state=reason=seq=challenge=session=completed=0;
    enabled_sample=pending=torque_trial=false;
    worst_position=worst_effort=worst_speed=max_dt=0;
    frozen_torque=confirmed_ticks=motion_at=samples=0;
    test_vmax=200;
    lift=(ZLift){0};
    memset(stage_samples,0,sizeof(stage_samples));
    memset(stage_peak,0,sizeof(stage_peak));
    memset(stage_torque_peak,0,sizeof(stage_torque_peak));
    lift_trial=false;
    height_mm=speed_mm_s=0;
    clock_us=0;
}
int test_state(void) { return state; }
void test_send(const uint8_t p[32]) { command(p); }
int test_read(uint8_t p[32])
{
    if (!pending) return 0;
    memcpy(p,answer,32);
    pending=false;
    return 1;
}
void test_advance(unsigned us)
{
    uint64_t end=clock_us+us;
    while (clock_us<end) {
        if (end-clock_us>100) clock_us+=99;
        service();
    }
}
#else
static void send_cmd(const char *op,uint32_t id,uint32_t arg)
{
    uint8_t p[32]={0};
    memcpy(p,op,4); memcpy(p+4,&id,4); memcpy(p+8,&arg,4);
    memcpy(p+12,test_uid,12); memcpy(p+24,"ZP01UPD1",8);
    command(p);
}

int main(int argc,char **argv)
{
    assert(argc==2);
    int test=atoi(argv[1]);
    injected=2;
    z_poll_uplink();
    z_poll_uplink();
    assert(queued && queued_request[0]==2 && injected==1);
    queued=false;
    z_poll_uplink();
    assert(queued && queued_request[0]==1 && !injected);
    queued=false;
    if (test==34) {
        send_cmd("ZKTR",1,0);
        assert(state==ABORTED && !enables && !timeout_writes);
        send_cmd("ZPRE",2,1);
        send_cmd("ZARM",3,2);
        assert(state==ABORTED && !enables && !timeout_writes);
        return 0;
    }
    bad_profile=test==1;
    if (test==22 || test==24 || test>=30) test_vmax=200;
    if (test==23) test_vmax=201;
    if (test>=25 && test<30) test_timeout=0;
    bad_timeout_write=test==27;
    send_cmd("ZPRE",1,test>=26);
    if (test==1 || test==23 || test==25 || test==27) {
        assert(state==REJECTED && !enables && timeout_writes==(unsigned)(test==27));
        return 0;
    }
    assert(state==READY);
    if (test>=26 && test<30) assert(timeout_writes==1 && bus.timeout==500);
    if (test==28) test_timeout=0;
    if (test==2) send_cmd("ZOFF",1,0);
    send_cmd("ZARM",2,test>=40 ? 4 : test>=35 ? 3 : test>=30 ? 2 : 1);
    if (test==2) { assert(state==ABORTED && !enables); return 0; }
    if (test==28) { assert(state==REJECTED && !enables && timeout_writes==1); return 0; }
    assert(state==ARMED && challenge);
    uint32_t key=challenge;
    send_cmd("ZGO!",3,key);
    assert(state==ARMED && !enables);
    if (test==3) { clock_us=until-100; delay=100; }
    if (test==4) limit=4;
    if (test==5) shift=5;
    if (test==6) bad_enable=true;
    send_cmd("ZGO!",2,key);
    if (test>=3 && test<=5) {
        assert(!enables && state==ABORTED);
        assert(reason==(test==3?LINK:test==4?LIMIT_OR_CAN:WRONG_ORIGIN));
        return 0;
    }
    assert(enables==1);
    if (test!=6) assert(state==ACTIVE);
    switch (test) {
    case 35:
    case 36:
    case 37:
    case 38:
    case 39:
    case 40:
    case 41:
        jam=test==36;
        wrong_way=test==37;
        for (unsigned i=0;i<LIFT_TICKS && state==ACTIVE;++i) {
            clock_us=next_tick;
            if (i%8==0 && !(test==38 && i>400)) send_cmd("ZKEY",key,seq+1);
            if ((test==39 && i==400) || (test==41 && lift.stage==1)) upper.raw_high=8;
            service();
        }
        assert(stops==1 && peak_lift_mnm<=850);
        if (test==40) assert(stage_samples[0] && stage_samples[1] && stage_samples[2]);
        if (test==41) assert(stage_samples[0] && !stage_samples[2]);
        if (test==35 || test==40) {
            assert(state==DONE && reason==NORMAL && lift.travel.up_counts>32768);
            assert(fabsf(z_travel_mm(&lift.travel)-10)<.1f);
        } else {
            assert(state==ABORTED);
            assert(reason==(test==36 ? PINNED : test==37 ? REVERSED : test==38 ? LINK : LIMIT_OR_CAN));
        }
        send_cmd("ZGO!",2,key);
        assert(enables==1);
        return 0;
    case 30:
    case 31:
    case 32:
    case 33:
        breakaway=test==30 ? 170 : test==31 ? 201 : test==32 ? 50 : 169;
        for (unsigned i=0;i<TORQUE_TICKS && state==ACTIVE;++i) {
            clock_us=next_tick;
            if (i%8==0) send_cmd("ZKEY",key,seq+1);
            service();
        }
        assert(completed==(test==30 ? 443U : test==31 ? 640U : test==32 ? 68U : 442U));
        assert(reason==(test==31 ? PINNED : NORMAL));
        if (motion_at) assert(completed-motion_at==50);
        for (unsigned i=1;i<completed;++i) assert(trace[i][0]<=trace[i-1][0]);
        assert(trace[completed-1][0]==(test==30 ? -170 : test==31 ? -200 : test==32 ? -50 : -140));
        for (unsigned i=0;i<=200;++i) {
            float torque=signed_value(z_torque_code(i),10);
            assert(torque>=-(float)i/1000-.00001f && torque<-(float)i/1000+.005f);
        }
        break;
    case 0:
    case 22:
    case 26:
    case 20:
    case 21:
        pinned=test==20;
        reverse_motion=test==21;
        for (unsigned i=0;i<N;++i) {
            clock_us=next_tick;
            if (i%8==0) send_cmd("ZKEY",key,seq+1);
            service();
            if (state!=ACTIVE) break;
        }
        if (pinned) { assert(reason==PINNED && completed==65); break; }
        if (reverse_motion) { assert(reason==REVERSED && completed<50); break; }
        assert(state==DONE && samples==N && completed==N && trace[N-1][0]==0);
        assert(trace[50][0]==-157);
        for (unsigned i=1;i<N;++i) {
            assert(trace[i][0]>=-157 && trace[i][0]<=0);
            assert(i<65 ? trace[i][0]<=trace[i-1][0] : trace[i][0]>=trace[i-1][0]);
            assert(abs(trace[i][0]-trace[i-1][0])<=6);
        }
        break;
    case 6: assert(reason==ENABLE); break;
    case 7: upper.raw_high=4; break;
    case 8: upper.raw_high=8; break;
    case 9: bad_input=true; break;
    case 10: clock_us=until; break;
    case 11: bad_sample=true; clock_us=next_tick; break;
    case 12: bad_stop=true; send_cmd("ZOFF",2,0); break;
    case 13: send_cmd("ZKEY",key,1); send_cmd("ZKEY",key,1); break;
    case 14: clock_us=next_tick+1001; break;
    case 15: upper.uplink_failed=1; break;
    case 16: clock_us=next_tick; delay=100; until=clock_us+50; break;
    case 17: send_cmd("ZOFF",2,0); break;
    case 18: limit=8; clock_us=next_tick; break;
    case 19: send_cmd("ZKEY",key,2); break;
    case 24: test_velocity=2056; clock_us=next_tick; break;
    case 29: report_disabled=true; clock_us=next_tick; break;
    default: abort();
    }
    service();
    if (test==24) assert(reason==SPEED);
    assert(stops==1 && state==((test==0 || test==22 || test==26 || test==30 || test==32 || test==33)?DONE:test==12?STOP_UNKNOWN:ABORTED));
    if (test==11 || test==29) {
        send_cmd("ZERR",7,0);
        uint32_t kind;
        memcpy(&kind,answer+12,4);
        assert(reason==FEEDBACK && kind==(test==11?Z_RX_TIMEOUT:Z_DRIVE_STATUS));
        if (test==29) assert(answer[24]==2);
    }
    unsigned terminal=state, count=samples;
    upper.raw_high=upper.uplink_failed=0; bad_input=false;
    send_cmd("ZKEY",key,seq+1); send_cmd("ZPRE",1,0); send_cmd("ZARM",2,test>=40 ? 4 : test>=35 ? 3 : test>=30 ? 2 : 1);
    send_cmd("ZGO!",2,key); service();
    assert(state==terminal && enables==1 && samples==count && stops==1);
    return 0;
}
#endif
