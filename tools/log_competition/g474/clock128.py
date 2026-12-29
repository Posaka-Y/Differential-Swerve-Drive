"""Offline one-shot 128 MHz overlay for the coil-locked G474 replay image."""
from pathlib import Path
import hashlib
import sys

root = Path(sys.argv[1])/'firmware'
binary = root/'build/canonical-relay/central_v3_g474.bin'
if hashlib.sha256(binary.read_bytes()).hexdigest() != '450943f2508abfd7ae1255190e9b08c9002597d63dc4194280ba1643effea788':
    raise ValueError("requires verified codec bench")


def edit(name, old, new):
    f = root/'canonical'/name
    text = f.read_text()
    if text.count(old) != 1:
        raise ValueError(old)
    f.write_text(text.replace(old,new))


usb='central_v3_usb.c'
edit(usb,'void dsd_usb_early_boot(void)', '''bool bench_fast;
void dsd_usb_early_boot(void)''')
edit(usb,'    const int requested=', '''    bench_fast=(RCC_CSR&(1u<<28)) && dfu_request==0x128c10c4u;
    const int requested=''')
edit(usb,'    if (coding->bit_rate!=DFU_TOUCH_BPS', '''    if (coding->bit_rate==128000 && !bench_fast && !(GPIOC->ODR&2u) && !(GPIOC->IDR&2u)) {
        tud_disconnect();
        clock_delay_ms(100);
        dfu_request=0x128c10c4u;
        system_reset();
    }
    if (coding->bit_rate!=DFU_TOUCH_BPS''')
main='central_v3_main.cpp'
edit(main,'static bool clock_hse16()', '''extern "C" bool bench_fast;
static bool clock_hse16()''')
edit(main,'    RCC->CR|=1u<<24;', '''    if(bench_fast){
        // Range 1 only. Enable PWR clock for VOS readback. RM0440 table, 4 WS.
        RCC->APB1ENR1|=1u<<28;
        (void)RCC->APB1ENR1;
        auto& cr1=*(volatile uint32_t*)0x40007000;
        auto& acr=*(volatile uint32_t*)0x40022000;
        if(((cr1>>9)&3)!=1)return back_to_hsi();
        acr=(acr&~15u)|4u;
        if((acr&15)!=4)return back_to_hsi();
        RCC->PLLCFGR=3u|(32u<<8)|(1u<<24); // 8 / 1 * 32 / 2
    }
    RCC->CR|=1u<<24;''')
edit(main,'    RCC->CFGR=(RCC->CFGR&~3u)|3u;                           // SYSCLK = PLL (16 MHz, 0 wait states)', '''    if(bench_fast){
        // Step via HCLK /2 before reaching 128 MHz. PCLK1 and 2 end at 16 MHz.
        RCC->CFGR=(RCC->CFGR&~0x3ff0u)|0x3680u;
        for(volatile int i=0;i<100;i++){}
    }
    RCC->CFGR=(RCC->CFGR&~3u)|3u;''')
edit(main,'    RCC->CR|=1u<<19;', '''    if(bench_fast){
        for(volatile int i=0;i<100;i++){}
        RCC->CFGR&=~0xf0u;
        asm volatile("dsb\\nisb":::"memory");
        // Keep the existing SysTick and clock_micros timebase at 16 MHz.
        SYSTICK->CTRL=0;
        SYSTICK->VAL=0;
        SYSTICK->CTRL=SYSTICK_CTRL_TICKINT|SYSTICK_CTRL_ENABLE;
        if((RCC->CFGR&0x3fffu)!=0x360fu)return false;
    }
    RCC->CR|=1u<<19;''')
edit(main,'    hse_clock=clock_hse16();','    if(!bench_fast)hse_clock=clock_hse16();')
edit(main,'    if (!boot ||', '''    if(bench_fast && !(hse_clock=clock_hse16())){
        *(volatile uint32_t*)0xe000ed0c=0x05fa0004;
        for(;;){}
    }
    *(volatile uint32_t*)0xe000edfc|=1u<<24;
    *(volatile uint32_t*)0xe0001000|=1u;
    if (!boot ||''')
edit('replay.h','uint32_t(done)};', '''*(volatile uint32_t*)0xe0001004,*(volatile uint32_t*)0x40021008,uint32_t(done)};''')
