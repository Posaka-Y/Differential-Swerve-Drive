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
void upper_hw_init(void) {}
uint64_t upper_time_us(void) { return clock_us; }
void upper_service(void) { clock_us++; }
bool upper_receive(uint8_t p[32]) { (void)p; return false; }
static uint8_t answer[32];
static bool pending;
void upper_reply(uint8_t p[35]) { memcpy(answer,p,32); pending=true; }
bool update_boot_request(const uint8_t p[32],const uint8_t uid[12])
{ (void)p; (void)uid; return false; }
_Noreturn void odom_reset(void) { abort(); }
bool z_input_ok(void) { return !bad_input; }
bool z_read_profile(z_bus_t *b)
{
    b->mode=1; b->timeout=500; b->pmax=12.5f; b->vmax=30; b->tmax=10;
    return !bad_profile;
}
static void reply(uint8_t *d,bool on,unsigned pos)
{
    uint8_t data[8]={on?0x12:2,pos>>8,pos,0x80,8,0,30,30};
    memcpy(d,data,8);
}
bool z_poll_disabled(z_bus_t *b,uint8_t d[8])
{ (void)b; reply(d,false,32000); return true; }
bool z_enable(z_bus_t *b,uint8_t d[8])
{ (void)b; ++enables; reply(d,true,32000); return !bad_enable; }
bool z_sample(z_bus_t *b,uint16_t p,bool on,uint8_t d[8])
{
    (void)b;
    if (on) ++samples;
    clock_us+=delay;
    upper.raw_high|=limit;
    reply(d,on,pinned ? 32000 : reverse_motion ? 64000U-p : p+shift);
    return !bad_sample;
}
bool z_halt(z_bus_t *b,uint8_t d[8])
{ ++stops; ++b->halt_attempts; reply(d,false,32000); b->disabled=!bad_stop; return !bad_stop; }

#ifdef Z_HOST_BRIDGE
void test_reset(void)
{
    bus=(z_bus_t){0};
    enc=(HomeEncoder){0};
    state=reason=seq=challenge=session=completed=0;
    enabled_sample=pending=false;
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
    bad_profile=test==1;
    send_cmd("ZPRE",1,0);
    if (test==1) { assert(state==REJECTED && !enables); return 0; }
    assert(state==READY);
    if (test==2) send_cmd("ZOFF",1,0);
    send_cmd("ZARM",2,1);
    if (test==2) { assert(state==ABORTED && !enables); return 0; }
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
    case 0:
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
    default: abort();
    }
    service();
    assert(stops==1 && state==(test==0?DONE:test==12?STOP_UNKNOWN:ABORTED));
    unsigned terminal=state, count=samples;
    upper.raw_high=upper.uplink_failed=0; bad_input=false;
    send_cmd("ZKEY",key,seq+1); send_cmd("ZPRE",1,0); send_cmd("ZARM",2,1);
    send_cmd("ZGO!",2,key); service();
    assert(state==terminal && enables==1 && samples==count && stops==1);
    return 0;
}
#endif
