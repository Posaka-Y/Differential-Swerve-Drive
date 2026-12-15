/* Upper body r0.1. J301 CAN1 is the only maintenance bus. J401 CAN2
 * acknowledges traffic, with one optional, bounded DM parameter read.
 * No PWM, LED strip, motion, motor enable, configuration or routing. */
#include "platform/upper_f405.h"
#include "platform/odom_update.h"
#include <string.h>

#define REG(a) (*(volatile uint32_t *)(a))
enum { RCC=0x40023800, GA=0x40020000, GB=0x40020400, GC=0x40020800,
       CAN1=0x40006400, CAN2=0x40006800, FLASH=0x40023c00 };
volatile upper_diag_t upper __attribute__((section(".diagnostic")));
upper_slot_t slots[UPPER_SLOTS];
static odom_packet_t group;
static uint32_t previous;
static uint64_t ticks;
static uint8_t transition[6];

static _Noreturn void fault(uint32_t n)
{
    upper.fault=n;
    REG(GB+24)=1U<<11;
    for (;;) {}
}
void Default_Handler(void) { fault(0xbadfa017U); }

static void wait_bits(uint32_t addr,uint32_t mask,uint32_t value,uint32_t code)
{
    for (unsigned i=0; i<2000000; ++i)
        if ((REG(addr)&mask)==value) return;
    fault(code);
}

static void can_pins(uint32_t port,unsigned rx)
{
    unsigned shift=2*rx, af=4*(rx-8);
    REG(port+36)=(REG(port+36)&~(255U<<af))|(0x99U<<af);
    REG(port+12)=(REG(port+12)&~(15U<<shift))|(1U<<shift);
    REG(port+8)|=15U<<shift;
    REG(port)=(REG(port)&~(15U<<shift))|(10U<<shift);
}

static void can_init(uint32_t base)
{
    REG(base)=(1U<<6)|(1U<<4)|1U; /* ABOM, NART, leave sleep */
    wait_bits(base+4,1,1,base+1);
    REG(base+28)=0x00140002U; /* 24 MHz / (3 * 8) = 1 Mbps, 75% */
}

uint64_t upper_time_us(void)
{
    uint32_t cycle=REG(0xe0001004U);
    ticks+=(uint32_t)(cycle-previous);
    previous=cycle;
    return ticks/48;
}

void upper_hw_init(void)
{
#ifdef UPPER_LOADER
    REG(0xe000ed08U)=0x08000000U;
    upper.magic=0x55424f54U; /* UBOT */
#else
    REG(0xe000ed08U)=UPDATE_BASE;
    upper.magic=0x554d4f4eU; /* UMON */
#endif
    upper.tag=UPPER_TAG;
    REG(RCC+0x30)|=7U;
    (void)REG(RCC+0x30);
    /* On-board LEDs only. Leave PA6, PA7, PA8 and PB6 as reset inputs. */
    REG(GA)=(REG(GA)&~(3U<<10))|(1U<<10);
    REG(GB)=(REG(GB)&~(15U<<20))|(5U<<20);
    REG(GB+24)=3U<<26;
    REG(GC)&=~4095U;
    REG(GC+12)&=~4095U;
    upper.raw_high=upper.stable_high=REG(GC+16)&63;
    REG(RCC)|=1U<<16;
    wait_bits(RCC,1U<<17,1U<<17,1);
    REG(RCC+8)=1;
    wait_bits(RCC+8,12,4,2);
    REG(FLASH)=0x301U;
    REG(RCC+4)=8U|(192U<<6)|(1U<<16)|(1U<<22)|(4U<<24);
    REG(RCC)|=1U<<24;
    wait_bits(RCC,1U<<25,1U<<25,3);
    REG(RCC+8)=2U|(4U<<10);
    wait_bits(RCC+8,12,8,4);
    REG(0xe000edfcU)|=1U<<24;
    REG(0xe0001004U)=0;
    REG(0xe0001000U)|=1U;
    wait_bits(0xe0001000U,1,1,5);
    REG(RCC+0x40)|=1U<<25;
    (void)REG(RCC+0x40);
    can_pins(GA,11);
    can_init(CAN1);
    uint32_t banks=1;
#ifndef UPPER_LOADER
    REG(RCC+0x40)|=1U<<26;
    (void)REG(RCC+0x40);
    can_pins(GB,12);
    can_init(CAN2);
    banks|=1U<<14;
#endif
    /* Shared filter bank 0 accepts only J301 standard data ID 0x6b5.
     * Bank 14 on J401 records bus activity, never forwards it as a request. */
    REG(CAN1+0x200)=(REG(CAN1+0x200)&~(63U<<8))|(14U<<8)|1U;
    REG(CAN1+0x21c)=0;
    REG(CAN1+0x204)=0;
    REG(CAN1+0x20c)=banks;
    REG(CAN1+0x214)=0;
    REG(CAN1+0x240)=UPPER_REQUEST<<21;
    REG(CAN1+0x244)=0xffe00006U;
#ifndef UPPER_LOADER
    REG(CAN1+0x240+14*8)=0;
    REG(CAN1+0x244+14*8)=0;
#endif
    REG(CAN1+0x21c)=banks;
    REG(CAN1+0x200)&=~1U;
    REG(CAN1)&=~1U;
    wait_bits(CAN1+4,1,0,6);
#ifndef UPPER_LOADER
    REG(CAN2)&=~1U; /* no wait: a disconnected motor bus must not block J301 */
#endif
}

static bool receive(uint32_t base,volatile uint32_t *overrun,uint32_t *id,
                    uint32_t *dlc,uint8_t data[8])
{
    uint32_t status=REG(base+12);
    if (status&16) { ++*overrun; REG(base+12)=16; }
    if (!(status&3)) return false;
    uint32_t raw=REG(base+0x1b0), lo=REG(base+0x1b8),hi=REG(base+0x1bc);
    *dlc=REG(base+0x1b4)&15;
    REG(base+12)=32;
    if ((raw&6) || *dlc>8) { ++upper.ignored; return false; }
    *id=raw>>21;
    memcpy(data,&lo,4);
    memcpy(data+4,&hi,4);
    if (*dlc<8) memset(data+*dlc,0,8-*dlc);
    return true;
}

#ifndef UPPER_LOADER
static uint64_t read_at;
static bool read_pending;
static void motor_poll(uint64_t now)
{
    upper.motor_esr=REG(CAN2+24);
    if (read_pending) {
        uint32_t tsr=REG(CAN2+8);
        if (tsr&1U) {
            if (!(tsr&2U)) ++upper.read_failed;
            REG(CAN2+8)=1;
            read_pending=false;
        } else if (now-read_at>5000) REG(CAN2+8)=1U<<7;
    }
    uint32_t id,dlc;
    uint8_t data[8];
    if (!receive(CAN2,&upper.overrun,&id,&dlc,data)) return;
    ++upper.motor_rx;
    unsigned i=0;
    while (i<upper.used && slots[i].id!=id) ++i;
    if (i==UPPER_SLOTS) { ++upper.ignored; return; }
    if (i==upper.used) ++upper.used;
    upper_slot_t *s=&slots[i];
    s->id=id;
    s->ms=upper.ms;
    s->dlc=dlc;
    memcpy(s->data,data,8);
    ++s->count;
}

/* No arbitrary motor TX path. The only possible payloads read MST_ID or
 * ESC_ID (reg 7/8), or send one Disable (0xFD) to one specified DM drive,
 * whose reply carries position, speed, torque and temperatures. Neither
 * enables nor writes the drive. One-shot per host request, no startup probe. */
bool upper_read_id(uint32_t node,uint32_t reg)
{
    uint64_t now=upper_time_us();
    const bool refresh=reg==0xfdU;
    if (!node || node>15 || (reg!=7 && reg!=8 && !refresh) || read_pending ||
        now-read_at<(refresh ? 40000U : 250000U) || (REG(CAN2+4)&3) || (REG(CAN2+24)&7) ||
        !(REG(CAN2+8)&(1U<<26))) return false;
    REG(CAN2+8)=1;
    REG(CAN2+0x184)=refresh ? 8 : 4;
    REG(CAN2+0x188)=refresh ? 0xffffffffU : (node|(0x33U<<16)|(reg<<24));
    REG(CAN2+0x18c)=refresh ? 0xfdffffffU : 0;
    read_at=now;
    read_pending=true;
    ++upper.read_requests;
    REG(CAN2+0x180)=((refresh ? node : 0x7ffU)<<21)|1U;
    return true;
}
#endif

void upper_service(void)
{
    uint64_t now=upper_time_us();
#ifndef UPPER_LOADER
    motor_poll(now);
#endif
    uint32_t ms=(uint32_t)(now/1000);
    if (ms==upper.ms) return;
    upper.ms=ms;
    upper.uplink_esr=REG(CAN1+24);
    upper.raw_high=REG(GC+16)&63U;
    for (unsigned i=0;i<6;++i) {
        uint32_t mask=1U<<i;
        if (!((upper.raw_high^upper.stable_high)&mask)) transition[i]=0;
        else if (++transition[i]==10) {
            upper.stable_high^=mask;
            transition[i]=0;
            if (upper.stable_high&mask) ++upper.rises[i];
            else ++upper.falls[i];
        }
    }
    REG(GA+24)=1U<<(ms%1000<500?5:21);
    REG(GB+24)=1U<<(((upper.uplink_esr|upper.motor_esr)&7)?11:27);
#ifndef UPPER_LOADER
    REG(GB+24)=1U<<(upper.stable_high?10:26);
#else
    REG(GB+24)=1U<<(ms%200<100?10:26);
#endif
}

bool upper_receive(uint8_t packet[32])
{
    uint32_t id,dlc;
    uint8_t f[8];
    if (!receive(CAN1,&upper.uplink_overrun,&id,&dlc,f) || id!=UPPER_REQUEST ||
        dlc!=8 || !odom_fragment(&group,f,upper_time_us())) return false;
    memcpy(packet,group.data,32);
    return true;
}

void upper_reply(uint8_t packet[35])
{
    odom_wrap(packet);
    for (unsigned part=0;part<5;++part) {
        uint8_t f[8]={(uint8_t)(0xe0U+part)};
        uint32_t lo,hi;
        memcpy(f+1,packet+7*part,7);
        memcpy(&lo,f,4);
        memcpy(&hi,f+4,4);
        if (!(REG(CAN1+8)&(1U<<26))) { ++upper.uplink_failed; return; }
        REG(CAN1+8)=1;
        REG(CAN1+0x184)=8;
        REG(CAN1+0x188)=lo;
        REG(CAN1+0x18c)=hi;
        REG(CAN1+0x180)=((uint32_t)UPPER_REPLY<<21)|1U;
        uint64_t start=upper_time_us();
        while (!(REG(CAN1+8)&1U)) {
            upper_service();
            if (upper_time_us()-start>3000) {
                REG(CAN1+8)=1U<<7;
                ++upper.uplink_failed;
                return;
            }
        }
        if (!(REG(CAN1+8)&2U)) { ++upper.uplink_failed; return; }
    }
}
