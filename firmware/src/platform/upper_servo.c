#include "platform/upper_servo.h"
#define REG(a) (*(volatile uint32_t *)(a))
#define T(off) REG(0x40010000U+(off))
#define A(off) REG(0x40020000U+(off))
#define RCC(off) REG(0x40023800U+(off))

bool servo_busy(void) { return (T(0)&1U)!=0; }
bool servo_level(void) { return (A(0x10)&(1U<<8))!=0; }
unsigned servo_count_us(void) { return T(0x24); }

bool servo_prepare(void)
{
    /* Same 48 MHz PLL and undivided APB2 as upper_hw_init. */
    if ((RCC(8)&0xe0fcU)!=8U || ((A(0)>>16)&3U) || servo_level()) return false;
    RCC(0x44)|=1U;
    (void)RCC(0x44);
    RCC(0x24)|=1U;
    RCC(0x24)&=~1U;
    T(0)=8U;                        /* one-pulse, up counter, no trigger */
    T(0x28)=47;                     /* 1 MHz */
    T(0x2c)=9999;
    T(0x30)=0;
    T(0x34)=8500;
    T(0x18)=7U<<4;                  /* PWM2, compare written only while stopped */
    T(0x14)=1;                      /* load prescaler, CNT=0 */
    T(0x10)=0;
    T(0x20)=1;                      /* CC1E only */
    T(0x44)=1U<<15;                 /* MOE, active high */
    A(0x24)=(A(0x24)&~15U)|1U;     /* PA8 AF1 */
    A(4)&=~(1U<<8);
    A(12)=(A(12)&~(3U<<16))|(2U<<16);
    A(0)=(A(0)&~(3U<<16))|(2U<<16);
    return !servo_busy() && !servo_level() && T(0x24)==0;
}

bool servo_pulse(unsigned us)
{
    if (us<1400 || us>1600 || servo_busy() || servo_level() || T(0x24)) return false;
    T(0x34)=10000U-us;
    T(0x10)=0;
    T(0)=9U;
    return servo_busy();
}

void servo_release(void)
{
    /* Called after the counter stopped, or on a timer fault. */
    if (RCC(0x44)&1U) {
        T(0x44)=0;
        T(0)=0;
        T(0x20)=0;
    }
    A(0)&=~(3U<<16);
    A(12)=(A(12)&~(3U<<16))|(2U<<16);
    A(0x24)&=~15U;
    RCC(0x44)&=~1U;
}
