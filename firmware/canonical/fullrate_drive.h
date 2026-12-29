#pragma once
#include "drive_v3_app.h"
#include "protocol/current_burst.h"
#include "protocol/v3_trace.h"
#include <math.h>
#include "../../tools/fullrate/fullrate.h"

typedef struct {
    FullLog log;
    current_burst_t burst;
    uint16_t missed, failed;
    bool window, rpm_event;
    uint64_t boot, epoch;
    bool capturing;
} DriveCapture;

static inline void capture_request(DriveCapture *c,const drive_app_t *d,const void *payload,uint8_t len)
{
    const uint8_t *wire=payload;
    if ((len!=16 && (len!=20 || memcmp(wire+16,"FR01",4))) || d->permitted || c->capturing ||
        c->burst.size || c->burst.arm.epoch || c->log.enabled ||
        c->log.ending || c->log.tail_size || c->log.used) return;
    uint64_t boot,epoch;
    memcpy(&boot,wire,8);
    memcpy(&epoch,wire+8,8);
    if (!boot || !epoch || !d->prepared || d->session.central_boot!=boot ||
        d->session.epoch!=epoch) return;
    c->boot=boot;
    c->epoch=epoch;
    c->window=len==16;
    c->missed=c->failed=0;
    c->rpm_event=false;
    if (c->window) burst_arm(&c->burst,wire);
    full_arm(&c->log,!c->window);
}

static inline void capture_tick(DriveCapture *c,const drive_app_t *d,uint32_t ms,
                                const drive_sample_t *m,const int16_t raw_rpm[2],
                                const int16_t cmd[2],bool sent)
{
    if (!c->log.enabled && !c->burst.arm.epoch) return;
    if (d->session.central_boot!=c->boot || d->session.epoch!=c->epoch || !d->permitted) {
        if (c->capturing) {
            if (c->window) {
                if (c->burst.remaining && c->burst.fill) burst_finish(&c->burst);
                c->burst.arm.epoch=0;
            } else {
                full_finish(&c->log);
                c->log.ending=true;
            }
            c->capturing=false;
            c->log.enabled=false;
        } else if (!d->prepared || d->session.epoch!=c->epoch || d->session.central_boot!=c->boot) {
            c->log.enabled=false;
            c->burst.arm.epoch=0;
        }
        return;
    }
    c->capturing=true;
    int16_t values[]={cmd[0],cmd[1],m->actual_current[0],m->actual_current[1]};
    unsigned fresh=m->rotor_updated[0] | (m->rotor_updated[1]<<1);
    if (!sent && c->failed<UINT16_MAX) ++c->failed;
    if (c->window) {
        burst_sample(&c->burst,ms,d->active.sequence,d->active.wheel_rpm_milli!=0,values,fresh,sent);
        return;
    }
    full_sample(&c->log,ms,d->active.sequence,values,raw_rpm[0],raw_rpm[1],m->rotor,fresh,sent);
}
