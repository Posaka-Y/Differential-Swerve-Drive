#include "upper_v3_app.h"
#include "generated/robot_constants.h"
#include <math.h>
#include <string.h>

// F405 r0.1, HSI16 polling. PA11/12 uplink, PB12/13 actuators, PA8 J601.
#define REG(a) (*(volatile uint32_t *)(a))
enum { RCC=0x40023800, PA=0x40020000, PB=0x40020400, PC=0x40020800,
       CAN1=0x40006400, CAN2=0x40006800, TIM1=0x40010000 };
static upper_app_t app;
static uint32_t ms, z_at, r_at;
static uint16_t z_raw, r_raw;
static float z_mm, r_mm, vz, vr;
static bool dm_enabled, fault;

void Default_Handler(void)
{
    REG(TIM1+0x44)=0;
    for (;;) {}
}

static void af(unsigned port, unsigned pin, unsigned fn)
{
    unsigned addr=port+36, shift=4*(pin-8);
    REG(addr)=(REG(addr)&~(15u<<shift))|(fn<<shift);
    REG(port+8)|=3u<<(2*pin);
    REG(port)=(REG(port)&~(3u<<(2*pin)))|(2u<<(2*pin));
}

static void init(void)
{
    REG(RCC+0x30)|=7;
    REG(RCC+0x40)|=3u<<25;
    REG(RCC+0x44)|=1;
    REG(PC)&=~4095u;
    af(PA,8,1);
    REG(TIM1+0x28)=15;
    REG(TIM1+0x2c)=9999;
    REG(TIM1+0x18)=0x68;
    REG(TIM1+0x20)=1;
    REG(TIM1+0x14)=1;
    REG(TIM1)=1;
    af(PA,11,9); af(PA,12,9);
    af(PB,12,9); af(PB,13,9);
    for (unsigned bus=CAN1;bus<=CAN2;bus+=0x400) {
        REG(bus)=0x51; // ABOM, no retransmission of stale current
        while (!(REG(bus+4)&1)) {}
        REG(bus+28)=0x001c0000; // 16 tq at 1 Mbps
    }
    REG(CAN1+0x200)=(14<<8)|1;
    REG(CAN1+0x21c)=0;
    REG(CAN1+0x20c)=(1<<14)|1;
    REG(CAN1+0x240)=CAN1_UPPER_GOAL<<21;
    REG(CAN1+0x244)=0xffe00006;
    REG(CAN1+0x21c)=(1<<14)|1;
    REG(CAN1+0x200)&=~1u;
    REG(CAN1)&=~1u;
    REG(CAN2)&=~1u;
    REG(0xe000edfcU)|=1u<<24;
    REG(0xe0001000U)|=1;
}

static bool tx(unsigned bus, unsigned slot, unsigned id, uint32_t lo, uint32_t hi)
{
    if (!(REG(bus+8)&(1u<<(26+slot)))) {
        REG(bus+8)=1u<<(7+8*slot);
        return false;
    }
    unsigned box=bus+0x180+16*slot;
    REG(box+4)=8; REG(box+8)=lo; REG(box+12)=hi;
    REG(box)=(id<<21)|1;
    return true;
}

static bool state(uint16_t id, const uint8_t *data)
{
    uint32_t words[2];
    memcpy(words,data,8);
    return tx(CAN1,0,id,words[0],words[1]);
}

static void actuate(bool on, int16_t up, int16_t out, uint16_t pulse)
{
    REG(TIM1+0x34)=pulse;
    REG(TIM1+0x44)=pulse ? 1u<<15 : 0;
    uint16_t current=(uint16_t)-out;
    if (r_at && !tx(CAN2,1,0x200,(current>>8)|((current&255u)<<8),0) && on) fault=true;
    if (!on && dm_enabled) {
        tx(CAN2,0,2,0xffffffff,0xfdffffff);
    } else if (ms%4==0) {
        if (!on || !dm_enabled) {
            tx(CAN2,0,2,0xffffffff,on ? 0xfcffffff : 0xfdffffff);
        } else {
            // DM3519 MIT mode, Kp=0, Kd code 200, positive torque lowers Z.
            unsigned code=((10000-up)*4095+10000)/20000;
            uint32_t hi=(12<<8)|((128u|(code>>8))<<16)|((code&255)<<24);
            if (!tx(CAN2,0,2,0x00800000|(z_raw>>8)|((z_raw&255u)<<8),hi)) fault=true;
        }
    }
}

static void receive(unsigned bus)
{
    if (!(REG(bus+12)&3)) return;
    unsigned header=REG(bus+0x1b0), id=header>>21, len=REG(bus+0x1b4)&15;
    uint32_t words[]={REG(bus+0x1b8),REG(bus+0x1bc)};
    REG(bus+12)=32;
    if ((header&6) || len!=8) return;
    const uint8_t *d=(const uint8_t *)words;
    if (bus==CAN1) upper_rx(&app,ms,id,d,len);
    else if (id==0x201) {
        uint16_t raw=d[0]*256+d[1];
        int16_t rpm=d[2]*256+d[3];
        if (raw>=8192 || fabsf((float)rpm)>11000 || d[6]>=75) fault=true;
        int delta=((int)r_raw-raw+12288)%8192-4096;
        if (r_at) r_mm+=delta*.00038352431f;
        vr=-rpm*.0523598776f;
        r_raw=raw; r_at=ms;
    } else if (id==0x12 && (d[0]==2 || d[0]==0x12)) {
        dm_enabled=d[0]==0x12;
        uint16_t raw=d[1]*256+d[2];
        if (d[6]>=75 || d[7]>=75) fault=true;
        if (z_at && ms!=z_at) {
            int delta=(int16_t)(z_raw-raw);
            if (app.output.enabled && fabsf((float)delta)>2410.f*(ms-z_at+1)) fault=true;
            float step=delta*(358.75f/1201154);
            z_mm+=step;
            vz=.6f*vz+.4f*step*1000/(ms-z_at);
        }
        z_raw=raw; z_at=ms;
    }
}

int main(void)
{
    init();
    upper_app_init(&app,(upper_io_t){actuate,state},0); // SIL clearance, bench validation required
    uint32_t last=REG(0xe0001004U);
    for (;;) {
        receive(CAN1);
        receive(CAN2);
        uint32_t cycles=REG(0xe0001004U)-last;
        if (cycles<16000) continue;
        ms+=cycles/16000;
        last+=cycles/16000*16000;
        unsigned pins=REG(PC+16);
        uint8_t limits=((pins&8)?UPPER_Z_MAX:0)|((pins&4)?UPPER_Z_MIN:0)|
                       ((pins&32)?UPPER_R_MIN:0)|((pins&16)?UPPER_R_MAX:0);
        if (limits&UPPER_Z_MAX) z_mm=1000*DSD_UPPER_BODY_URDF_LIMITS_Z_M_1;
        if (limits&UPPER_Z_MIN) z_mm=1000*DSD_UPPER_BODY_URDF_LIMITS_Z_M_0;
        if (limits&UPPER_R_MIN) r_mm=1000*DSD_UPPER_BODY_URDF_LIMITS_R_M_0;
        if (limits&UPPER_R_MAX) r_mm=1000*DSD_UPPER_BODY_URDF_LIMITS_R_M_1;
        upper_feedback_t m={can1_sat16(lroundf(z_mm*10)),can1_sat16(lroundf(r_mm*10)),INT16_MIN,limits};
        bool fresh=z_at && r_at && ms-z_at<10 && ms-r_at<10;
        upper_tick(&app,ms,m,vz,vr,fresh && !fault && !(REG(CAN2+24)&4));
    }
}
