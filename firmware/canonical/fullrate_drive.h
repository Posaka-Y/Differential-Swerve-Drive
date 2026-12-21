#pragma once
#include "drive_v3_app.h"
#include "../../tools/fullrate/fullrate.h"

typedef struct {
    FullLog log;
    uint64_t boot, epoch;
    bool capturing;
} DriveCapture;

static inline void capture_request(DriveCapture *c,const drive_app_t *d,const void *payload,uint8_t len)
{
    const uint8_t *wire=payload;
    if (len!=20 || memcmp(wire+16,"FR01",4) || d->permitted || c->capturing ||
        c->log.ending || c->log.tail_size || c->log.used) return;
    uint64_t boot,epoch;
    memcpy(&boot,wire,8);
    memcpy(&epoch,wire+8,8);
    if (!boot || !epoch || !d->prepared || d->session.central_boot!=boot ||
        d->session.epoch!=epoch) return;
    c->boot=boot;
    c->epoch=epoch;
    full_arm(&c->log,true);
}

static inline void capture_tick(DriveCapture *c,const drive_app_t *d,uint32_t ms,
                                const drive_sample_t *m,const int16_t raw_rpm[2],
                                const int16_t cmd[2],bool sent)
{
    if (!c->log.enabled) return;
    if (d->session.central_boot!=c->boot || d->session.epoch!=c->epoch || !d->permitted) {
        if (c->capturing) {
            full_finish(&c->log);
            c->log.ending=true;
            c->capturing=false;
            c->log.enabled=false;
        } else if (!d->prepared) c->log.enabled=false;
        return;
    }
    c->capturing=true;
    int16_t values[]={cmd[0],cmd[1],m->actual_current[0],m->actual_current[1]};
    unsigned fresh=m->rotor_updated[0] | (m->rotor_updated[1]<<1);
    full_sample(&c->log,ms,d->active.sequence,values,raw_rpm[0],raw_rpm[1],m->rotor,fresh,sent);
}
