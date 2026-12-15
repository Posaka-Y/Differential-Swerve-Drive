/* PA6 TIM3_CH1 AF2, TIM3 update to DMA1 Stream 2 Channel 5 (RM0090).
 * Timer 48 MHz. Match the existing LED board's 800 kbit/s RGB waveform.
 * Each transfer contains its own all-black second frame and reset tail. */
#include "platform/upper_tape.h"
#define REG(a) (*(volatile uint32_t *)(a))
#define A(x) REG(0x40020000U+(x))
#define T(x) REG(0x40000400U+(x))
#define RCC(x) REG(0x40023800U+(x))
#define D(x) REG(0x40026000U+(x))
#define S(x) D(0x40U+(x))

enum { BITS=64*24, LENGTH=16000, CLEAR=LENGTH-BITS-256, ALL=0x3d0000,
       ERRORS=0x0d0000, FINISHED=1U<<21, ZERO=15, ONE=30 };
static uint16_t wave[LENGTH];
static uint32_t seen, dma_error;
static bool enabled;

unsigned tape_pins(void) { return (A(16)>>6)&3U; }
uint32_t tape_flags(void) { return seen|dma_error; }

bool tape_begin(void)
{
    if ((RCC(8)&0x1cfcU)!=0x1008U || (A(0)&(15U<<12)) || tape_pins()) return false;
    RCC(0x30)|=1U<<21;
    RCC(0x40)|=2;
    (void)RCC(0x40);
    RCC(0x20)|=2;
    RCC(0x20)&=~2U;
    if (S(0)&1U) return false;
    A(24)=3U<<22;
    A(0)=(A(0)&~(15U<<12))|(5U<<12);
    A(8)|=3U<<12;
    A(32)=(A(32)&~(15U<<24))|(2U<<24);
    T(0x28)=0;
    T(0x2c)=59;
    T(0x18)=(6U<<4)|(1U<<3);
    T(0x20)=1;
    T(0x34)=0;
    T(0x14)=1;
    T(0x10)=0;
    /* Zero duty is reset/latch. An off pixel is 24 short HIGH pulses. */
    for (unsigned i=0;i<BITS;++i) wave[i]=wave[CLEAR+i]=ZERO;
    A(0)=(A(0)&~(3U<<12))|(2U<<12);
    enabled=true;
    A(24)=1U<<7;
    return true;
}

bool tape_send(unsigned pixel,unsigned channel,unsigned brightness)
{
    if (!enabled || (S(0)&1U) || (T(0)&1U) || pixel>=12 || channel>=3 ||
        brightness>12 || tape_pins()!=2) return false;
    for (unsigned i=0;i<12*24;++i) wave[i]=ZERO;
    for (unsigned bit=0;bit<8;++bit)
        if (brightness&(0x80U>>bit)) wave[pixel*24+channel*8+bit]=ONE;
    D(8)=ALL;
    T(0x34)=0;
    T(0x14)=1;
    T(0x10)=0;
    S(4)=LENGTH;
    S(8)=0x40000434U;
    S(12)=(uint32_t)wave;
    S(20)=0;
    __asm volatile("dmb" ::: "memory");
    S(0)=(5U<<25)|(3U<<16)|(1U<<13)|(1U<<11)|(1U<<10)|(1U<<6)|1U;
    T(0x0c)=1U<<8;
    T(0)=(1U<<7)|1U;
    return true;
}

int tape_poll(void)
{
    uint32_t flags=D(0)&ALL;
    unsigned pins=tape_pins();
    seen|=1U<<pins;
    if ((flags&ERRORS) || !(pins&2)) {
        dma_error|=flags&ERRORS;
        return -1;
    }
    if (!(flags&FINISHED)) return 0;
    T(0x0c)=0;
    T(0)=0;
    S(0)=0;
    if (S(4) || pins!=2) return -1;
    return 1;
}

void tape_disable(void)
{
    if (!enabled) return;
    A(24)=1U<<23;
    T(0x0c)=0;
    T(0)=0;
    S(0)=0;
    A(24)=3U<<22;
    A(0)=(A(0)&~(15U<<12))|(5U<<12);
    seen|=1U<<tape_pins();
    enabled=false;
}
