/* Fixed requests for a single supported Z joint. No C610 TX, no persistent
 * configuration, no auto-clear, no zero assignment. APB1 bxCAN2 in NART. */
#include "platform/upper_z_probe.h"
#include "platform/upper_f405.h"
#include "z_lift.h"
#include <math.h>
#include <string.h>

#define CAN(off) (*(volatile uint32_t *)(0x40006800U+(off)))
#define GPIOC_IDR (*(volatile uint32_t *)0x40020810U)
enum { ENABLE_TRIAL_TIMEOUT_TICKS = 500, TIMEOUT_REGISTER = 9 };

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

static void feedback_fault(z_bus_t *b, enum z_feedback_fault kind, uint32_t detail,
                           const upper_slot_t *slot)
{
    b->feedback=(z_feedback_diagnostic_t){.kind=kind,.detail=detail,.esr=CAN(24)};
    if (slot) memcpy(b->feedback.data,slot->data,8);
}

/* Require a new, matching, standard data frame. A disable is attempted
 * even with an active contact, bad telemetry or a failed upstream link. */
static bool exchange(z_bus_t *b,uint32_t id,uint32_t lo,uint32_t hi,
                     int reg,bool halt,unsigned wait,uint8_t reply[8])
{
    uint32_t last[UPPER_SLOTS];
    const bool write=reg>=0 && (uint8_t)(lo>>16)==0x55;
    upper_service();
    if (!halt && !z_input_ok()) {
        feedback_fault(b,Z_RX_INTERLOCK,0,0);
        return false;
    }
    for (unsigned i=0;i<UPPER_SLOTS;++i) {
        last[i]=slots[i].count;
        if (i<upper.used && !halt && slots[i].id!=0x12 && !r_idle(&slots[i])) {
            feedback_fault(b,Z_RX_FRAME,slots[i].id,&slots[i]);
            return false;
        }
    }
    uint64_t start=upper_time_us();
    if (!(CAN(8)&(1U<<26))) {
        if (!halt) feedback_fault(b,Z_TX_BUSY,CAN(8),0);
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
        z_poll_uplink();
        if (!halt && !z_input_ok()) break;
        if (!sent) {
            uint32_t status=CAN(8);
            if (!(status&1U)) continue;
            CAN(8)=1;
            /* Never reissue a command on an ambiguous TX failure. */
            if (!(status&2U)) {
                if (!halt) feedback_fault(b,Z_TX_FAILED,status,0);
                ++b->faults;
                return false;
            }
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
                feedback_fault(b,Z_RX_FRAME,s->id|(s->dlc<<16),s);
                ++b->faults;
                return false;
            }
            const uint8_t *d=s->data;
            if (reg>=0) {
                if (d[0]!=2 || d[1] || (d[2]!=0x33 && !(write && d[2]==0x55)) ||
                    d[3]!=(unsigned)reg) return false;
                if (write) {
                    uint32_t echoed;
                    memcpy(&echoed,d+4,4);
                    if (echoed!=hi) return false;
                }
            } else if ((d[0]&15U)!=2 || (!d[1] && (d[2]==0x33 || d[2]==0x55))) {
                if (halt) continue;
                feedback_fault(b,Z_RX_PAYLOAD,s->id,s);
                return false;
            }
            memcpy(reply,d,8);
            ++b->replies;
            return true;
        }
    }
    if (!sent) CAN(8)=1U<<7;
    /* Some driver versions do not reply to a RAM write. A separate
     * matching register read is mandatory before accepting the setting. */
    if (write && sent && z_input_ok()) return true;
    if (!halt) feedback_fault(b,z_input_ok()?Z_RX_TIMEOUT:Z_RX_INTERLOCK,sent,0);
    ++b->faults;
    return false;
}

bool z_set_trial_timeout(z_bus_t *b)
{
    const uint32_t address=2U|((uint32_t)TIMEOUT_REGISTER<<24);
    uint8_t d[8];
    if (b->timeout || !exchange(b,0x7ff,address|0x00550000U,ENABLE_TRIAL_TIMEOUT_TICKS,
                                TIMEOUT_REGISTER,false,10000,d)) return false;
    uint64_t start=upper_time_us();
    while (upper_time_us()-start<10000) {
        upper_service();
        if (!z_input_ok()) return false;
    }
    if (!exchange(b,0x7ff,address|0x00330000U,0,TIMEOUT_REGISTER,false,10000,d)) return false;
    memcpy(&b->timeout,d+4,4);
    return b->timeout==ENABLE_TRIAL_TIMEOUT_TICKS;
}

bool z_read_mapping(z_bus_t *b,uint32_t values[5])
{
    /* Fixed read-only diagnostic on disabled node 2. */
    const uint8_t regs[]={1,20,21,22,23};
    uint8_t d[8];
    if (!z_poll_disabled(b,d)) return false;
    for (unsigned i=0;i<5;++i) {
        uint64_t start=upper_time_us();
        while (upper_time_us()-start<3000) upper_service();
        if (!exchange(b,0x7ff,0x00330002U|((uint32_t)regs[i]<<24),0,
                      regs[i],false,10000,d)) return false;
        memcpy(&values[i],d+4,4);
    }
    return true;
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
    if (!exchange(b,2,0xffffffffU,0xfdffffffU,-1,false,10000,d)) return false;
    return d[0]==2;
}

bool z_enable(z_bus_t *b,uint8_t d[8])
{
    return exchange(b,2,0xffffffffU,0xfcffffffU,-1,false,4000,d);
}

/* MIT mode. Setpoint variable only within a small interval checked by main.
 * Kp=21*500/4095, Kd=205*5/4095. Nearest representable zero velocity and
 * feedforward torque. These gains are carried in each command frame. */
bool z_sample(z_bus_t *b,uint16_t p,bool damped,uint8_t d[8])
{
    const unsigned kp=damped ? 21 : 0, kd=damped ? 205 : 0;
    uint8_t frame[8]={(uint8_t)(p>>8),(uint8_t)p,0x80,0,(uint8_t)kp,
                      (uint8_t)(kd>>4),(uint8_t)((kd<<4)|8),0};
    uint32_t lo,hi;
    memcpy(&lo,frame,4);
    memcpy(&hi,frame+4,4);
    return exchange(b,2,lo,hi,-1,false,2500,d);
}

static bool torque_frame(z_bus_t *b,uint16_t p,unsigned milli_nm,unsigned kd,uint8_t d[8])
{
    if (milli_nm>LIFT_MAX_MNM || b->tmax!=10.f) return false;
    /* Zero stiffness. Local damping acts between host feedback updates. */
    unsigned code=z_torque_code(milli_nm);
    uint32_t lo=(p>>8)|((uint32_t)(p&255)<<8)|0x00800000U;
    uint32_t hi=((kd>>4)<<8)|(((kd&15U)<<4 | (code>>8))<<16)|((code&255U)<<24);
    return exchange(b,2,lo,hi,-1,false,2500,d);
}

bool z_upward_torque(z_bus_t *b,uint16_t p,unsigned milli_nm,uint8_t d[8])
{
    return milli_nm<=200 && torque_frame(b,p,milli_nm,0,d);
}

bool z_lift_torque(z_bus_t *b,uint16_t p,unsigned milli_nm,uint8_t d[8])
{
    return torque_frame(b,p,milli_nm,LIFT_KD_CODE,d);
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
