/* Fixed requests for a single supported Z joint. No C610 TX, no persistent
 * configuration, no auto-clear, no zero assignment. APB1 bxCAN2 in NART. */
#include "platform/upper_z_probe.h"
#include "platform/upper_f405.h"
#include <math.h>
#include <string.h>

#define CAN(off) (*(volatile uint32_t *)(0x40006800U+(off)))
#define GPIOC_IDR (*(volatile uint32_t *)0x40020810U)

bool z_input_ok(void)
{
    return !((GPIOC_IDR|upper.stable_high)&12U) && !upper.fault && !upper.ignored &&
           !upper.overrun && !upper.uplink_overrun && !(upper.uplink_esr&7) &&
           !(CAN(24)&7) && !(CAN(4)&3);
}

static bool r_idle(const upper_slot_t *s)
{
    int16_t rpm=(int16_t)((uint16_t)s->data[2]<<8|s->data[3]);
    return s->id==0x201U && s->dlc==8 && s->data[0]<32 && rpm>=-5 && rpm<=5;
}

/* Require a new, matching, standard data frame. A disable is attempted
 * even with an active contact, bad telemetry or a failed upstream link. */
static bool exchange(z_bus_t *b,uint32_t id,uint32_t lo,uint32_t hi,
                     int reg,bool halt,unsigned wait,uint8_t reply[8])
{
    uint32_t last[UPPER_SLOTS];
    upper_service();
    if (!halt && !z_input_ok()) return false;
    for (unsigned i=0;i<UPPER_SLOTS;++i) {
        last[i]=slots[i].count;
        if (i<upper.used && !halt && slots[i].id!=0x12 && !r_idle(&slots[i])) return false;
    }
    uint64_t start=upper_time_us();
    if (!(CAN(8)&(1U<<26))) {
        CAN(8)=1U<<7;
        return false;
    }
    CAN(8)=1;
    CAN(0x184)=8;
    CAN(0x188)=lo;
    CAN(0x18c)=hi;
    CAN(0x180)=(id<<21)|1U;
    bool sent=false;
    while (upper_time_us()-start<wait) {
        upper_service();
        if (!halt && !z_input_ok()) break;
        if (!sent) {
            uint32_t status=CAN(8);
            if (!(status&1U)) continue;
            CAN(8)=1;
            /* Never reissue a command on an ambiguous TX failure. */
            if (!(status&2U)) { ++b->faults; return false; }
            sent=true;
        }
        for (unsigned i=0;i<upper.used;++i) {
            const upper_slot_t *s=&slots[i];
            if (s->count==last[i]) continue;
            uint32_t increment=s->count-last[i];
            last[i]=s->count;
            if (r_idle(s)) continue;
            if (s->id!=0x12 || s->dlc!=8 || increment!=1) {
                if (halt) continue;
                ++b->faults;
                return false;
            }
            const uint8_t *d=s->data;
            if (reg>=0) {
                if (d[0]!=2 || d[1] || d[2]!=0x33 || d[3]!=(unsigned)reg) return false;
            } else if ((d[0]&15U)!=2 || (!d[1] && (d[2]==0x33 || d[2]==0x55))) {
                if (halt) continue;
                return false;
            }
            memcpy(reply,d,8);
            ++b->replies;
            return true;
        }
    }
    if (!sent) CAN(8)=1U<<7;
    ++b->faults;
    return false;
}

bool z_read_profile(z_bus_t *b)
{
    const uint8_t regs[7]={7,8,9,10,21,22,23};
    uint32_t words[7]={0};
    for (unsigned i=0;i<7;++i) {
        uint8_t d[8];
        if (!exchange(b,0x7ff,0x00330002U|((uint32_t)regs[i]<<24),0,
                      regs[i],false,10000,d)) return false;
        memcpy(&words[i],d+4,4);
        uint64_t now=upper_time_us();
        while (upper_time_us()-now<2500) upper_service();
    }
    if (words[0]!=18 || words[1]!=2) return false;
    b->timeout=words[2];
    b->mode=words[3];
    memcpy(&b->pmax,words+4,4);
    memcpy(&b->vmax,words+5,4);
    memcpy(&b->tmax,words+6,4);
    return true;
}

bool z_poll_disabled(z_bus_t *b,uint8_t d[8])
{
    if (!exchange(b,0x7ff,0x00cc0002U,0,-1,false,10000,d)) return false;
    return d[0]==2;
}

bool z_enable(z_bus_t *b,uint8_t d[8])
{
    return exchange(b,2,0xffffffffU,0xfcffffffU,-1,false,4000,d);
}

/* MIT mode. Setpoint variable only within a small interval checked by main.
 * Kp=16*500/4095, Kd=205*5/4095. Nearest representable zero velocity and
 * feedforward torque. The drive has no setting written by this firmware. */
bool z_sample(z_bus_t *b,uint16_t p,bool damped,uint8_t d[8])
{
    const unsigned kp=damped ? 16 : 0, kd=damped ? 205 : 0;
    uint8_t frame[8]={(uint8_t)(p>>8),(uint8_t)p,0x80,0,(uint8_t)kp,
                      (uint8_t)(kd>>4),(uint8_t)((kd<<4)|8),0};
    uint32_t lo,hi;
    memcpy(&lo,frame,4);
    memcpy(&hi,frame+4,4);
    return exchange(b,2,lo,hi,-1,false,2500,d);
}

bool z_halt(z_bus_t *b,uint8_t d[8])
{
    for (unsigned i=0;i<4;++i) {
        ++b->halt_attempts;
        if (exchange(b,2,0xffffffffU,0xfdffffffU,-1,true,4000,d) && d[0]==2) {
            b->disabled=1;
            return true;
        }
    }
    if (exchange(b,0x7ff,0x00cc0002U,0,-1,true,4000,d) && d[0]==2) {
        b->disabled=1;
        return true;
    }
    return false;
}
