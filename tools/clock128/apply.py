"""Apply the run clock to a clean hash-verified DEV7/DEV4 build only."""
from pathlib import Path
import sys
root=Path(sys.argv[1])
central=root/'central_v3_main.cpp'
s=central.read_text()
a=s.index('// System clock 16 MHz')
b=s.index('static bool estop_ok()',a)
s=s[:a]+'''#include "platform/run128.h"
static bool hse_clock;
static bool clock_ok() {
    return hse_clock && (RCC->CFGR&0x3fffu)==0x360fu && (RCC->CR&(1u<<25));
}
extern "C" void NMI_Handler(){
    // CSS fallback changes the timebase. Latch OFF until hardware reset.
    GPIOC->BSRR=2u<<16;
    for(;;){}
}

'''+s[b:]
s=s.replace('return (GPIOC->IDR&5)==4;', 'return clock_ok() && (GPIOC->IDR&5)==4;')
s=s.replace('    hse_clock=clock_hse16();','')
s=s.replace('    if (!boot ||','    hse_clock=run128(true);\n    if (!boot ||')
assert s.count('run128(true)')==1 and 'clock_ok() && (GPIOC' in s
central.write_text(s)
drive=root/'drive_v3_main.c'
s=drive.read_text().replace('#include "platform/clock.h"','#include "platform/clock.h"\n#include "platform/run128.h"')
s=s.replace('    uint64_t boot = drive_jig_next_boot();','''    uint64_t boot = drive_jig_next_boot();
#ifdef DSD_DRIVE_CAN_APP
    const bool fast_ready=run128(false);
#endif''')
s=s.replace('    drive_watchdog_start();','''    if(!fast_ready)selftest|=0x80000000u;
    drive_watchdog_start();''')
assert 'else if (!selftest || f.id==V2_ESTOP)' in s and s.count('run128(false)')==1
drive.write_text(s)
