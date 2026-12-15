/* Free-horn servo bench. No motor data, position feedback or motion permission. */
#include "platform/upper_f405.h"
#include "platform/upper_servo.h"
#include "platform/odom_update.h"
#include <string.h>

__attribute__((used,section(".update_marker"))) const uint8_t marker[16]=UPDATE_MARKER;

enum { IDLE, ARMED, RUNNING, DONE, STOPPED, EXPIRED, FAULT };
static struct {
    uint32_t state, key, arm_token, seq, profile, issued, complete, high, low, peak_gap;
    uint64_t deadline, start, launched;
    bool seen_high,seen_low;
} run;

static unsigned width(unsigned frame)
{
    /* 100 Hz. Settle, +100 us, -100 us, centre, with 4 us steps. */
    if (run.profile==1 || frame<45) return 1500;
    if (frame<70) return 1500+4*(frame-44);
    if (frame<95) return 1600;
    if (frame<145) return 1600-4*(frame-94);
    if (frame<170) return 1400;
    if (frame<195) return 1400+4*(frame-169);
    return 1500;
}

static void stop(unsigned reason)
{
    run.key=0;
    if (run.state==RUNNING) {
        /* Never cut a normal pulse in half. OPM finishes in <=10 ms even
         * without software. Leave the pin as a pulled-down input. */
        uint64_t limit=upper_time_us()+11000;
        while (servo_busy() && upper_time_us()<limit) {}
        if (servo_busy()) reason=FAULT;
        servo_release();
    }
    run.state=reason;
}

static bool quiet(void)
{
    return !upper.fault && !upper.motor_rx && !upper.overrun && !upper.ignored &&
           !upper.uplink_overrun && !(upper.uplink_esr&7) && !(upper.motor_esr&7);
}

static void service(void)
{
    upper_service();
    uint64_t now=upper_time_us();
    if (run.state!=ARMED && run.state!=RUNNING) return;
    if (!quiet()) { stop(FAULT); return; }
    if (now>=run.deadline) { stop(EXPIRED); return; }
    if (run.state!=RUNNING) return;
    if (now-run.start>2500000U) { stop(FAULT); return; }
    if (run.issued) {
        if (servo_busy()) {
            if (now-run.launched>11000) { stop(FAULT); return; }
            unsigned tick=servo_count_us();
            bool high=servo_level();
            if (tick>500 && tick<8000 && !high) run.seen_low=true;
            if (tick>8700 && tick<9900 && high) run.seen_high=true;
            return;
        }
        if (run.seen_low) ++run.low;
        if (run.seen_high) ++run.high;
        ++run.complete;
        if (!run.seen_high || !run.seen_low || servo_level()) { stop(FAULT); return; }
        if (run.complete==(run.profile==1 ? 45U : 240U)) { stop(DONE); return; }
        uint64_t dt=now-run.launched;
        if (dt>11000) { stop(FAULT); return; }
        if (dt>run.peak_gap) run.peak_gap=(uint32_t)dt;
    }
    run.seen_low=run.seen_high=false;
    run.launched=now;
    if (!servo_pulse(width(run.issued))) { stop(FAULT); return; }
    ++run.issued;
}

static void command(const uint8_t req[32])
{
    uint32_t token,arg;
    memcpy(&token,req+4,4);
    memcpy(&arg,req+8,4);
    if (!token || memcmp(req+28,"UPD1",4) || memcmp(req+12,ODOM_UID,12)) return;
    bool valid=!memcmp(req+24,"SV01",4);
    uint64_t now=upper_time_us();
    uint8_t packet[35]={0};
    uint32_t w[5]={0};
    if (valid && !memcmp(req,"SOFF",4)) {
        if (run.state==RUNNING || run.state==ARMED) stop(STOPPED);
        return;
    }
    if (run.state==RUNNING) {
        if (valid && !memcmp(req,"SKEY",4) && token==run.key && arg==run.seq+1 && arg<200) {
            run.seq=arg;
            run.deadline=now+120000;
        }
        return;
    }
    if (valid && !memcmp(req,"SGO!",4)) {
        if (run.state!=ARMED || !arg || arg!=run.key || token!=run.arm_token ||
            !quiet() || now>=run.deadline) return;
        run.state=RUNNING;
        run.start=now;
        run.deadline=now+120000;
        if (!servo_prepare()) stop(FAULT);
        return;
    }
    if (valid && !memcmp(req,"SARM",4)) {
        if (run.state==IDLE && quiet() && !servo_level() && (arg==1 || arg==2)) {
            run.state=ARMED;
            run.profile=arg;
            run.arm_token=token;
            run.key=((uint32_t)now^token^0x601a5081U)|1U;
            run.deadline=now+600000;
            w[0]=run.key;
        }
        w[1]=run.state;
        w[2]=run.profile;
    } else if (valid && !memcmp(req,"SOBS",4)) {
        w[0]=run.state;
        w[1]=run.complete;
        w[2]=run.high | (run.low<<16);
        w[3]=run.peak_gap;
        w[4]=run.seq | (run.profile<<16) | ((uint32_t)servo_level()<<24);
    } else if (!memcmp(req,"PING",4)) {
        w[0]=upper.tag;
        w[1]=upper.ms;
        memcpy(w+2,ODOM_UID,12);
    } else if (!memcmp(req,"STAT",4)) {
        w[0]=upper.ms;
        w[1]=upper.motor_rx;
        w[2]=upper.motor_esr;
        w[3]=upper.overrun;
        w[4]=upper.used | (upper.raw_high<<8) | (upper.stable_high<<16);
    } else if (!memcmp(req,"DIAG",4)) {
        w[0]=upper.uplink_esr;
        w[1]=upper.uplink_overrun;
        w[2]=upper.uplink_failed;
        w[3]=upper.ignored;
    } else if (!memcmp(req,"LIMT",4) && arg<6) {
        w[0]=upper.raw_high;
        w[1]=upper.stable_high;
        w[2]=upper.rises[arg];
        w[3]=upper.falls[arg];
        w[4]=arg;
    } else return;
    memcpy(packet,"UMN1",4);
    memcpy(packet+4,req+4,4);
    memcpy(packet+8,req,4);
    memcpy(packet+12,w,20);
    upper_reply(packet);
}

int main(void)
{
    upper_hw_init();
    for (;;) {
        uint8_t req[32];
        service();
        if (!upper_receive(req)) continue;
        if (update_boot_request(req,ODOM_UID)) { stop(STOPPED); odom_reset(); }
        command(req);
    }
}
