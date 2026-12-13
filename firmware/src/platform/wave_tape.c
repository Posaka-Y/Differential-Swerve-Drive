/* LED F303K8 only. Runs from CCM, with no calls back into the application.
 * PA6/TIM3 are inherited. DMA1 channel 3 must only see system SRAM. */
#include "platform/wave_tape.h"
#include "led_status.h"

#define REG(a) (*(volatile uint32_t *)(a))
#define NOW REG(0xe0001004U)
#define CAN 0x40006400U
#define TIM 0x40000400U
#define DMA 0x40020000U
#define CH3 (DMA+0x30U)
#define MS 64000U
enum { SLOTS = 64*24+256 };
/* RM0316 DMA data alignment. An 8-bit memory element is zero extended
 * on each halfword write to CCR1. Keep the entire 64-pixel frame. */
static uint8_t slots[SLOTS];
static uint32_t link, last, sent, drawn;
static unsigned flags, detail, report, pending;

void tape_start(uint32_t session_seq)
{
    link = session_seq;
    last = NOW-100*MS; /* application required a STATE less than 100 ms old */
    flags = 0x840;
    detail = 255;
    /* Write the black tail once so 40 Hz rendering cannot starve bxCAN. */
    for (unsigned i=LED_PIXELS*24; i<64*24; ++i) slots[i]=20;
    REG(DMA+4)=0xf00; /* disregard any completion left by the application */
    REG(0x48000018U) = 1U << 7;
}

void tape_state(uint32_t seq, uint32_t state)
{
    unsigned b = (state>>16)&255, d = state>>24;
    if (!link || NOW-last >= LED_TIMEOUT*MS || (uint16_t)link!=(uint16_t)seq || seq<=link ||
        (state&0xf000) || (b>100 && b!=255) ||
        ((state&64) ? (d>100 && d!=255) : d!=0)) return;
    link = seq;
    flags = (uint16_t)state;
    detail = (flags&64) ? d : 255;
    last = NOW;
}

unsigned tape_report(void) { return report; }

void tape_poll(bool busy)
{
    uint32_t now=NOW;
    if (now-drawn < 25*MS) return;
    drawn=now;
    if (now-last >= LED_TIMEOUT*MS) link=0;
    unsigned ms=now/MS;
    static const uint8_t alarms[] = {12,10,8,11,9,7,13};
    unsigned id=alarms[__builtin_ctz((flags&63U) | 64U)];
    if (!link && id!=12) id=11;
    /* STATUS uses mailbox 1. Leave mailbox 0 available for UPA1 fragments. */
    if (link && now-sent>=100*MS && (REG(CAN+8)&(1U<<27))) {
        sent=now;
        REG(CAN+0x194)=8;
        REG(CAN+0x198)=1U | (id<<8) | (link<<16);
        REG(CAN+0x19c)=(link>>16) | ((9U|((flags&1)<<1))<<16);
        REG(CAN+0x190)=(0x686U<<21)|1;
    }
    /* Count the PREVIOUS frame only after a successful DMA completion.
     * Bits 16..27 mark bar lengths 1..12, 28=flow, 29=TC observed during
     * Flash wait, 30=DMA fault or missed deadline. Low 16 bits saturate. */
    if (REG(CH3)&1U) {
        if ((REG(DMA)&0xa00U)==0x200U) {
            if ((uint16_t)report!=65535) ++report;
            report |= pending | (busy ? 1U<<29 : 0);
        } else report |= 1U<<30;
    }
    pending=0;
    REG(TIM+0x0c)=0;
    REG(TIM)=0;
    REG(CH3)=0;
    REG(DMA+4)=0xf00;
    unsigned t=ms%1000, color=64, lit=0;
    switch (id) {
        case 13:
            if (detail==255) {
                lit=1U<<(t*LED_PIXELS/1000);
                pending=1U<<28;
            } else {
                unsigned n=(LED_PIXELS*detail+50)/100;
                lit=(1U<<n)-1;
                if (n) pending=1U<<(15+n);
            }
            break;
        case 12: color=0x400000; lit=t<100 || (t>=200 && t<300) ? 4095 : 0; break;
        case 11: color=0x330c00; lit=t<500 ? 0x555 : 0xaaa; break;
        case 10: color=t%500<250 ? 0x251a00 : 0x400000; lit=4095; break;
        case 9: color=0x251a00; lit=t<500 ? 4095 : 0; break;
        case 8: color=0x400000; lit=ms%300<150 ? 4095 : 0; break;
        default: color=0x330c00; lit=4095; break;
    }
    for (unsigned p=0;p<LED_PIXELS;p++) {
        unsigned rgb=(lit&1) ? color : 0;
        lit>>=1;
        for (unsigned i=0;i<24;i++)
            slots[p*24+i]=((rgb<<i)&0x800000) ? 40 : 20;
    }
    /* BSS supplies the 256 low slots. One frame finishes in 2.24 ms. */
    REG(TIM+0x34)=0; REG(TIM+0x14)=1; REG(TIM+0x10)=0;
    REG(CH3+4)=SLOTS; REG(CH3+8)=TIM+0x34; REG(CH3+12)=(uint32_t)slots;
    REG(CH3)=(2U<<12)|(1U<<8)|(1U<<7)|(1U<<4)|1U;
    REG(TIM+0x0c)=1U<<8; REG(TIM)=129;
}
