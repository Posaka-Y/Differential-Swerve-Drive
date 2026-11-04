#include "control/drive_jog.h"

static int32_t magnitude(int32_t x) { return x < 0 ? -x : x; }
void drive_jog_stop(drive_jog_t *s, uint8_t reason) {
    s->active = false;
    s->reason = reason;
    /* Stops latch even before the first request. No reconnect restart. */
    s->used = true;
}
bool drive_jog_start(drive_jog_t *s, uint32_t now, uint32_t seq,
                     uint8_t mode, int16_t current, uint32_t duration,
                     const drive_jog_inputs_t *in) {
    if (s->used || !seq || mode < 1 || mode > 2 || !current ||
        magnitude(current) > JOG_MAX_CURRENT || !duration ||
        duration > JOG_MAX_MS || !in->link || !in->sensors || !in->bus_ok ||
        magnitude(in->rpm1) > 19 || magnitude(in->rpm2) > 19) return false;
    s->used = s->active = true;
    s->reason = JOG_ACTIVE;
    s->mode = mode; s->current = current; s->duration = duration;
    s->sequence = seq; s->started = now; s->start_angle = in->angle_counts;
    return true;
}
void drive_jog_step(drive_jog_t *s, uint32_t now,
                    const drive_jog_inputs_t *in, int16_t *m1, int16_t *m2) {
    *m1 = *m2 = 0;
    if (!s->active) return;
    if (!in->link) drive_jog_stop(s, JOG_LINK);
    else if (!in->sensors) drive_jog_stop(s, JOG_SENSOR);
    else if (!in->bus_ok) drive_jog_stop(s, JOG_BUS);
    else if (magnitude(in->rpm1) >= 760 || magnitude(in->rpm2) >= 760)
        drive_jog_stop(s, JOG_SPEED);
    else if (magnitude(in->angle_counts - s->start_angle) >= 114)
        drive_jog_stop(s, JOG_ANGLE); /* ~10 degrees, either mode */
    else if ((uint32_t)(now - s->started) >= s->duration)
        drive_jog_stop(s, JOG_DONE);
    if (s->active) {
        *m1 = s->current;
        *m2 = s->mode == 1 ? -s->current : s->current;
    }
}
uint32_t drive_jog_selftest(void) {
    drive_jog_inputs_t in = {true,true,true,0,0,0};
    drive_jog_t s = {0}; int16_t a,b;
    if (drive_jog_start(&s,0,1,1,1001,300,&in)) return 1;
    if (drive_jog_start(&s,0,1,1,1000,301,&in)) return 2;
    if (!drive_jog_start(&s,0,1,1,1000,300,&in)) return 3;
    drive_jog_step(&s,299,&in,&a,&b); if(a!=1000||b!=-1000)return 4;
    if(drive_jog_start(&s,299,2,2,1000,300,&in))return 5;
    drive_jog_step(&s,300,&in,&a,&b);if(a||b||s.reason!=JOG_DONE)return 6;
    if(drive_jog_start(&s,301,3,1,1,1,&in))return 7;
    s=(drive_jog_t){0};
    if(!drive_jog_start(&s,UINT32_MAX-99,1,2,-1000,300,&in))return 8;
    drive_jog_step(&s,199,&in,&a,&b);if(a!=-1000||b!=-1000)return 9;
    drive_jog_step(&s,200,&in,&a,&b);if(a||b)return 10;
    for(unsigned k=0;k<5;++k){
        s=(drive_jog_t){0};in=(drive_jog_inputs_t){true,true,true,0,0,0};
        if(!drive_jog_start(&s,0,1,1,300,300,&in))return 11;
        if(k==0)in.link=false;
        if(k==1)in.sensors=false;
        if(k==2)in.bus_ok=false;
        if(k==3)in.rpm2=-760;
        if(k==4)in.angle_counts=114;
        drive_jog_step(&s,1,&in,&a,&b);if(a||b||s.active)return 12+k;
        in=(drive_jog_inputs_t){true,true,true,0,0,0};
        drive_jog_step(&s,2,&in,&a,&b);if(a||b||s.active)return 17+k;
    }
    s=(drive_jog_t){0};drive_jog_stop(&s,JOG_STOP);
    if(drive_jog_start(&s,0,1,1,1,1,&in))return 22;
    return 0;
}
