/* J801 only, manually triggered. No PA8, PB6, motor command or automatic light on boot. */
#include "platform/upper_f405.h"
#include "platform/upper_tape.h"
#include "platform/odom_update.h"
#include <string.h>

__attribute__((used,section(".update_marker"))) const uint8_t marker[16]=UPDATE_MARKER;
enum { IDLE, ARMED, RUNNING, DONE, STOPPED, EXPIRED, FAULT };
enum { FRAMES=250 };
static unsigned state, ending, frames, lit, seq;
static uint32_t arm_token,key;
static uint64_t expires,start,frame_at;
static bool busy;

static bool healthy(void)
{
    return !upper.fault && !upper.motor_rx && !upper.ignored && !upper.overrun &&
           !upper.uplink_overrun && !(upper.uplink_esr&7) && !(upper.motor_esr&7);
}
static void finish(unsigned reason)
{
    tape_disable();
    state=reason;
    key=0;
    busy=false;
}

static void service(void)
{
    upper_service();
    if (state!=ARMED && state!=RUNNING) return;
    uint64_t now=upper_time_us();
    if (!healthy()) ending=FAULT;
    else if (!ending && now>=expires) ending=EXPIRED;
    if (busy) {
        int result=tape_poll();
        if (result<0 || now-frame_at>24000) { finish(FAULT); return; }
        if (!result) return; /* finish the trailing black frame even on cancel */
        busy=false;
        ++frames;
    }
    if (ending) { finish(ending); return; }
    if (state==ARMED || now-start<1000) return;
    if (frames==FRAMES) { finish(DONE); return; }
    if (now-start>5500000U) { finish(FAULT); return; }
    unsigned pixel=0,channel=0,duty=0;
    /* Three blank pairs first. Pixel zero red, green and blue, with gaps.
     * Follow by a single dim green dot for the first twelve addresses. */
    if (frames>=3 && frames<153 && (frames-3)%50<40) {
        channel=(frames-3)/50;
        duty=12;
    } else if (frames>=153 && frames<249) {
        pixel=(frames-153)/8;
        channel=1;
        duty=8;
    }
    if (!tape_send(pixel,channel,duty)) { finish(FAULT); return; }
    if (duty) ++lit;
    busy=true;
    frame_at=now;
}

static void request(const uint8_t req[32])
{
    uint32_t token,arg;
    memcpy(&token,req+4,4);
    memcpy(&arg,req+8,4);
    if (!token || memcmp(req+28,"UPD1",4) || memcmp(req+12,ODOM_UID,12)) return;
    bool valid=!memcmp(req+24,"LT01",4);
    uint64_t now=upper_time_us();
    if (valid && !memcmp(req,"LOFF",4)) {
        if (state==RUNNING || state==ARMED) ending=STOPPED;
        return;
    }
    if (state==RUNNING) {
        if (valid && !ending && !memcmp(req,"LKEY",4) && token==key && arg==seq+1 && arg<300) {
            seq=arg;
            expires=now+140000;
        }
        return;
    }
    if (update_boot_request(req,ODOM_UID)) odom_reset();
    if (valid && !memcmp(req,"LGO!",4)) {
        if (state==ARMED && token==arm_token && key && arg==key && !ending && healthy() && now<expires) {
            state=RUNNING;
            start=now;
            expires=now+140000;
            if (!tape_begin()) finish(FAULT);
        }
        return;
    }
    uint8_t reply[35]={0};
    uint32_t w[5]={0};
    if (valid && !memcmp(req,"LARM",4)) {
        if (state==IDLE && healthy() && !tape_pins() && arg==1) {
            state=ARMED;
            key=((uint32_t)now^token^0x801da7aU)|1U;
            arm_token=token;
            expires=now+600000;
            w[0]=key;
        }
        w[1]=state;
    } else if (valid && !memcmp(req,"LOBS",4)) {
        w[0]=state;
        w[1]=frames;
        w[2]=lit;
        w[3]=tape_flags();
        w[4]=seq|(tape_pins()<<16);
    } else if (!memcmp(req,"PING",4)) {
        w[0]=upper.tag;
        w[1]=upper.ms;
        memcpy(w+2,ODOM_UID,12);
    } else if (!memcmp(req,"STAT",4)) {
        w[0]=upper.ms;
        w[1]=upper.motor_rx;
        w[2]=upper.motor_esr;
        w[3]=upper.overrun;
        w[4]=upper.used|(upper.raw_high<<8)|(upper.stable_high<<16);
    } else if (!memcmp(req,"DIAG",4)) {
        w[0]=upper.uplink_esr;
        w[1]=upper.uplink_overrun;
        w[2]=upper.uplink_failed;
        w[3]=upper.ignored;
    } else return;
    memcpy(reply,"UMN1",4);
    memcpy(reply+4,req+4,4);
    memcpy(reply+8,req,4);
    memcpy(reply+12,w,20);
    upper_reply(reply);
}

int main(void)
{
    upper_hw_init();
    for (;;) {
        uint8_t req[32];
        service();
        if (upper_receive(req)) request(req);
    }
}
