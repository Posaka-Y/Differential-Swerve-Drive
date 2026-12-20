#pragma once
#include "platform/clock.h"
#include "platform/stm32g4xx_min.h"
#include <stdbool.h>

// Called once, after the boot journal write and before CAN init. No hot switch.
static inline bool clock_wait128(volatile uint32_t *reg,uint32_t mask,uint32_t value) {
    for(unsigned n=0;n<200000u;n++)if((*reg&mask)==value)return true;
    return false;
}

static inline bool run128(bool crystal) {
    // Reset HSI16, APB1/APB2 and SysTick run at 16 MHz before and after.
    if((RCC->CFGR&0x3ffc)!=4 || (RCC->CR&(3u<<24)))return false;
    RCC->APB1ENR1|=1u<<28;
    (void)RCC->APB1ENR1;
    if((*(volatile uint32_t*)0x40007000&0x600u)!=0x200u)return false;
    FLASH->ACR=(FLASH->ACR&~15u)|4u;
    if((FLASH->ACR&15)!=4)return false;
    if(crystal){
        RCC->CR|=1u<<16;
        if(!clock_wait128(&RCC->CR,1u<<17,1u<<17))return false;
    }
    RCC->PLLCFGR=(crystal?3u:18u)|(32u<<8)|(1u<<24); // HSE8 or HSI16/2, N32 R2
    RCC->CR|=1u<<24;
    if(!clock_wait128(&RCC->CR,1u<<25,1u<<25))return false;
    RCC->CFGR=(RCC->CFGR&~0x3ff0u)|0x3680u;
    for(volatile unsigned n=0;n<100;n++){}
    RCC->CFGR=(RCC->CFGR&~3u)|3u;
    if(!clock_wait128(&RCC->CFGR,12,12)){
        RCC->CFGR=(RCC->CFGR&~3u)|1u;
        if(clock_wait128(&RCC->CFGR,12,4))RCC->CFGR&=~0x3ff0u;
        return false;
    }
    for(volatile unsigned n=0;n<100;n++){}
    RCC->CFGR&=~0xf0u;
    __asm volatile("dsb\nisb":::"memory");
    SYSTICK->CTRL=0;
    SYSTICK->VAL=0;
    SYSTICK->CTRL=SYSTICK_CTRL_TICKINT|SYSTICK_CTRL_ENABLE;
    if(crystal)RCC->CR|=1u<<19;
    // Verify the core/timebase ratio before allowing control.
    *(volatile uint32_t*)0xe000edfc|=1u<<24;
    volatile uint32_t *dwt=(volatile uint32_t*)0xe0001000;
    dwt[0]|=1;
    uint32_t t=clock_millis();
    for(unsigned n=0;clock_millis()==t;n++) if(n>=200000u)return false;
    uint32_t start=dwt[1];
    t=clock_millis();
    for(unsigned n=0;clock_millis()-t<4;n++) if(n>=800000u)return false;
    uint32_t cycles=dwt[1]-start;
    return (RCC->CFGR&0x3fff)==0x360f && cycles>510000 && cycles<514000;
}
