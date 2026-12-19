/* F303K8 board adapter. HSE8 PLLx8, SYSCLK/TIM3=64MHz, APB1=32MHz.
 * CAN 1Mbps: BRP2, 1+11+4 TQ, sample75%. No automatic retransmission.
 * Timer/DMA waveform follows the verified tape_test_f303 adapter.
 */
#include "platform/led_f303.h"
#define R(a) (*(volatile uint32_t *)(a))
#define RCC 0x40021000UL
#define GPIO 0x48000000UL
#define CAN 0x40006400UL
#define TIM 0x40000400UL
#define DMA 0x40020000UL
#define CH3 (DMA+0x30UL)
#define SLOTS (64U*24U+256U)
volatile uint32_t led_diagnostic[32] __attribute__((section(".diagnostic")));
static uint16_t wave[SLOTS];
static uint32_t cycles,ms,remainder,frame_at;
static int busy;
static void fault(uint32_t code) {
    R(GPIO+0x18)=1U<<23;R(TIM+0x0C)=0;R(TIM)=0;R(CH3)=0;
    led_diagnostic[3]=code;for(;;){}
}
void Default_Handler(void) {fault(0xBADFA017U);}
static void wait_bits(uint32_t a,uint32_t mask,uint32_t value,unsigned code) {
    for(unsigned i=0;i<2000000;++i) if((R(a)&mask)==value) return;
    fault(code);
}
uint32_t led_hw_entropy(void) {return R(0xE0001004UL);}
uint32_t led_hw_now(void) {
    uint32_t c=led_hw_entropy(),delta=c-cycles;cycles=c;
    remainder+=delta;ms+=remainder/64000U;remainder%=64000U;
    led_diagnostic[1]=ms;
    R(GPIO+0x18)=ms%1000<200 ? 1U<<2 : 1U<<18;
    return ms;
}
void led_hw_init(void) {
    R(RCC+0x14)|=(1U<<17)|1U;(void)R(RCC+0x14);
    R(GPIO+0x18)=(1U<<5)|((1U<<2|1U<<3|1U<<6|1U<<7)<<16);
    uint32_t pins=(3U<<4)|(3U<<6)|(3U<<10)|(3U<<12)|(3U<<14);
    R(GPIO)=(R(GPIO)&~pins)|(1U<<4)|(1U<<6)|(1U<<10)|(1U<<12)|(1U<<14);
    R(RCC)|=1U<<16;wait_bits(RCC,1U<<17,1U<<17,1);
    R(0x40022000UL)=0x12;
    R(RCC+4)=(6U<<18)|(1U<<16)|(4U<<8); /* HSE PLL x8; APB1 /2 */
    R(RCC)|=1U<<24;wait_bits(RCC,1U<<25,1U<<25,2);
    R(RCC+4)|=2;wait_bits(RCC+4,12,8,3);
    R(0xE000EDFCUL)|=1U<<24;R(0xE0001004UL)=0;R(0xE0001000UL)|=1;
    R(RCC+0x1C)|=(1U<<25)|2U;(void)R(RCC+0x1C);
    R(GPIO+0x24)=(R(GPIO+0x24)&~0xFF000U)|0x99000U;
    R(GPIO+0x0C)=(R(GPIO+0x0C)&~(15U<<22))|(1U<<22);
    R(GPIO)=(R(GPIO)&~(15U<<22))|(10U<<22);
    R(CAN)=(1U<<6)|(1U<<4)|1U;wait_bits(CAN+4,1,1,4);
    R(CAN+0x1C)=0x003A0001U;
    R(CAN+0x200)=1;R(CAN+0x21C)=0;
#if defined(LED_CAN_MAINTENANCE) && !defined(LED_LOADER)
    /* RM0316 bxCAN: bank 0 masked, bank 1 two exact 32-bit standard data IDs. */
    R(CAN+0x204)=2;R(CAN+0x20C)=3;
#else
    R(CAN+0x204)=0;R(CAN+0x20C)=1;
#endif
    R(CAN+0x214)=0;
    R(CAN+0x240)=0x606U<<21;R(CAN+0x244)=(0x7CFU<<21)|6U; /* 606/616/626/636 only */
#ifdef LED_CAN_MAINTENANCE
#ifdef LED_LOADER
    R(CAN+0x20C)|=2U;
    R(CAN+0x248)=0x6b6U<<21;R(CAN+0x24C)=(0x7ffU<<21)|6U;
    R(CAN)&=~(1U<<4); /* only the loader retries lost arbitration */
    R(CAN+0x21C)=2;
#else
    R(CAN+0x248)=0x6b6U<<21;R(CAN+0x24C)=0x646U<<21; /* update and theme */
    R(CAN+0x21C)=3;
#endif
#else
    R(CAN+0x21C)=1;
#endif
    R(CAN+0x200)=0;R(CAN)&=~1U;wait_bits(CAN+4,1,0,5);
    R(TIM+0x28)=0;R(TIM+0x2C)=79;R(TIM+0x18)=(6U<<4)|(1U<<3);
    R(TIM+0x20)=1;R(TIM+0x34)=0;R(TIM+0x14)=1;
    R(GPIO+0x20)=(R(GPIO+0x20)&~(15U<<24))|(2U<<24);
    R(GPIO+8)|=3U<<12;R(GPIO)=(R(GPIO)&~(3U<<12))|(2U<<12);
    R(GPIO+0x18)=1U<<7;
    led_diagnostic[10]=R(RCC+4);led_diagnostic[11]=R(CAN+0x1C);
}
int led_hw_receive(uint16_t *id,uint8_t d[8]) {
    uint32_t f=R(CAN+0x0C);
    if(f&16U) {++led_diagnostic[8];R(CAN+0x0C)=16;}
    if(!(f&3U)) return 0;
    uint32_t raw=R(CAN+0x1B0),dlc=R(CAN+0x1B4)&15U;
    uint32_t lo=R(CAN+0x1B8),hi=R(CAN+0x1BC);R(CAN+0x0C)=32;
    if((raw&6U) || dlc!=8) {++led_diagnostic[9];return 0;}
    *id=(uint16_t)(raw>>21);
    for(unsigned i=0;i<4;++i) {d[i]=(uint8_t)(lo>>(i*8));d[i+4]=(uint8_t)(hi>>(i*8));}
    ++led_diagnostic[4];return 1;
}
int led_hw_send(uint16_t id,const uint8_t d[8]) {
    uint32_t tsr=R(CAN+8);
    if(tsr&1U) {if(tsr&2U) ++led_diagnostic[5];else ++led_diagnostic[6];R(CAN+8)=1;}
    if(!(R(CAN+8)&(1U<<26))) return 0;
    uint32_t lo=0,hi=0;
    for(unsigned i=0;i<4;++i) {lo|=(uint32_t)d[i]<<(8*i);hi|=(uint32_t)d[i+4]<<(8*i);}
    R(CAN+0x184)=8;R(CAN+0x188)=lo;R(CAN+0x18C)=hi;R(CAN+0x180)=((uint32_t)id<<21)|1;
    return 1;
}
uint32_t led_hw_errors(void) {led_diagnostic[7]=R(CAN+0x18);return led_diagnostic[7];}
int led_hw_busy(void) {
    if(!busy) return 0;
    if(R(DMA)&(1U<<11)) fault(6);
    if(R(DMA)&(1U<<9)) {
        /* Last 256 DMA values are zero; no blocking tail wait is needed. */
        R(TIM+0x0C)=0;R(TIM)=0;R(CH3)=0;busy=0;++led_diagnostic[2];return 0;
    }
    if(led_hw_now()-frame_at>20) fault(7);
    return 1;
}
void led_hw_frame(const uint8_t rgb[64][3]) {
    if(led_hw_busy()) return;
    for(unsigned p=0;p<64;++p) for(unsigned bit=0;bit<24;++bit)
        wave[p*24+bit]=(rgb[p][bit/8]&(1U<<(7-bit%8))) ? 40 : 20;
    for(unsigned i=64*24;i<SLOTS;++i) wave[i]=0;
    R(TIM)=0;R(TIM+0x0C)=0;R(CH3)=0;R(DMA+4)=0xF00;
    R(TIM+0x34)=0;R(TIM+0x14)=1;R(TIM+0x10)=0;
    R(CH3+4)=SLOTS;R(CH3+8)=TIM+0x34;R(CH3+12)=(uint32_t)wave;
    R(CH3)=(2U<<12)|(1U<<10)|(1U<<8)|(1U<<7)|(1U<<4)|1;
    frame_at=led_hw_now();busy=1;R(TIM+0x0C)=1U<<8;R(TIM)=(1U<<7)|1;
}
