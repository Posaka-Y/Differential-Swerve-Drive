#include "platform/drive_jig_boot.h"
#include <stdbool.h>
#include "platform/stm32g4xx_min.h"
#define R(a) (*(volatile uint32_t *)(a))
extern uint8_t _boot_journal_start;
static int ready(void){for(unsigned i=0;i<2000000;++i)if(!(FLASH->SR&FLASH_SR_BSY))return 1;return 0;}
uint64_t drive_jig_next_boot(void){
    if(!(FLASH->OPTR&(1U<<22)))return 0; /* DBANK required: 2KiB pages */
    /* Flash data-cache lines scanned as erased must not survive program/readback.
       Leave DCACHE disabled in this write-focused commissioning image. */
    FLASH->ACR&=~(1U<<10);FLASH->ACR|=1U<<12;FLASH->ACR&=~(1U<<12);
    __asm volatile("dsb\nisb":::"memory");
    uint32_t start=(uint32_t)&_boot_journal_start,next=start;
    for(uint32_t a=start;a<start+2048;a+=16)if(R(a)!=0xffffffffU||R(a+4)!=0xffffffffU||R(a+8)!=0xffffffffU||R(a+12)!=0xffffffffU)next=a+16;
    if(next>=start+2048||!ready())return 0;
    uint64_t boot=(next-start)/16+1;
    FLASH->KEYR=0x45670123;FLASH->KEYR=0xcdef89ab;if(FLASH->CR&FLASH_CR_LOCK)return 0;
    uint32_t words[4]={(uint32_t)boot,(uint32_t)(boot>>32),~(uint32_t)boot,~(uint32_t)(boot>>32)};bool ok=true;
    for(unsigned i=0;i<4;i+=2){FLASH->SR=FLASH_SR_CLEARABLE_FLAGS;FLASH->CR|=FLASH_CR_PG;R(next+i*4)=words[i];__asm volatile("isb":::"memory");R(next+(i+1)*4)=words[i+1];ok=ready()&&!(FLASH->SR&FLASH_SR_ERROR_FLAGS);FLASH->CR&=~FLASH_CR_PG;if(!ok)break;}
    FLASH->CR|=FLASH_CR_LOCK;
    for(unsigned i=0;i<4;++i)if(R(next+i*4)!=words[i])ok=false;
    return ok?boot:0;
}
