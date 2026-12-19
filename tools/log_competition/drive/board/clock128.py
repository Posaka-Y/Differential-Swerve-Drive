"""ID1 unpowered evaluation only. Build a separate 128 MHz variant from the verified 16 MHz bench."""
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

src = Path(sys.argv[1])
root = Path(tempfile.mkdtemp(dir='firmware/build',prefix='drive128-')).resolve()
print(root, flush=True)
if hashlib.sha256((src/'bench.bin').read_bytes()).hexdigest() != '12b7717a60a5d4e0906caa3dcc37656c70714a7bd54b3966b208b247eb310d3b':
    raise ValueError('incorrect base image')
for folder in ['firmware','central_firmware']:
    shutil.copytree(src/folder,root/folder,ignore=shutil.ignore_patterns('build'))
for f in ['fixture.bin','original.bin']:
    shutil.copy(src/f,root/f)
work=root/'firmware/canonical'

def build():
    subprocess.run(['bash','build_all_arm.sh','--can-apps'],cwd=work,check=True)
    return (root/'firmware/build/canonical-can/drive_v3_can_g474.bin').read_bytes()

if build() != (src/'bench.bin').read_bytes():
    raise ValueError('rebuild differs')

def edit(name,old,new):
    p=work/name
    s=p.read_text()
    assert s.count(old)==1,old
    p.write_text(s.replace(old,new))

main='drive_v3_main.c'
edit(main,'#include "eval.h"', '''#define REG32(addr) (*(volatile uint32_t *)(addr))
static uint32_t fast_at;
static void start_fast(void) {
    // Only called after ID1 idle/no-C620 checks. Independent watchdog remains enabled.
    if((RCC->CFGR&0x3ffc)!=4 || (RCC->CR&(3u<<24)))can_app_reset();
    RCC->APB1ENR1|=1u<<28;
    (void)RCC->APB1ENR1;
    if(((REG32(0x40007000)>>9)&3)!=1)can_app_reset();
    REG32(0x40022000)=(REG32(0x40022000)&~15u)|4u;
    if((REG32(0x40022000)&15)!=4)can_app_reset();
    RCC->PLLCFGR=2u|(1u<<4)|(32u<<8)|(1u<<24); // HSI16 /2 *32 /2
    RCC->CR|=1u<<24;
    while(!(RCC->CR&(1u<<25))) {}
    // Suspend both controllers for the short peripheral clock transition.
    FDCAN1->CCCR|=1;
    FDCAN2->CCCR|=1;
    while(!(FDCAN1->CCCR&FDCAN2->CCCR&1)) {}
    RCC->CFGR=(RCC->CFGR&~0x3ff0u)|0x3680u;
    for(volatile unsigned i=0;i<100;i++) {}
    RCC->CFGR=(RCC->CFGR&~3u)|3u;
    while((RCC->CFGR&12)!=12) {}
    for(volatile unsigned i=0;i<100;i++) {}
    RCC->CFGR&=~0xf0u;
    __asm volatile("dsb\\nisb":::"memory");
    SYSTICK->CTRL=0;
    SYSTICK->VAL=0;
    SYSTICK->CTRL=SYSTICK_CTRL_TICKINT|SYSTICK_CTRL_ENABLE;
    if((RCC->CFGR&0x3fff)!=0x360f)can_app_reset();
    FDCAN1->CCCR&=~1u;
    FDCAN2->CCCR&=~1u;
    while((FDCAN1->CCCR|FDCAN2->CCCR)&1) {}
    REG32(0xe000edfc)|=1u<<24;
    REG32(0xe0001000)|=1u;
    fast_at=clock_millis();
}
#include "eval.h"''')
edit(main,'&& !app.estop)started=true;', '''&& !app.estop && !fast_at){
                    burst_arm_t request;
                    memcpy(&request,f.data,sizeof request);
                    if(request.central_boot==32 && request.epoch==1) start_fast();
                }''')
edit(main,'        measure(ms,start,period,&app);','''        if(fast_at && ms-fast_at>110000u && ms>=fast_at)can_app_reset();
        if(fast_at && ms>=fast_at && ms-fast_at>=50)started=true;
        measure(ms,start,period,&app);''')
edit('eval.h','        memcpy(frame+8,&tick,4);','''        memcpy(frame+8,&tick,4);
#ifdef DSD_DRIVE_CAN_APP
        uint32_t counters[]={REG32(0xe0001004),clock_micros(),RCC->CFGR};
        memcpy(frame+12,counters,sizeof counters);
#endif''')
new=build()
(root/'bench.bin').write_bytes(new)
print('tag',hex(struct.unpack_from('<I',new,540)[0]))
p=Path(__file__).with_name('check.py').read_text()
p=p.replace('29,0','32,0').replace("'<Q',29","'<Q',32").replace("'<QQ',29","'<QQ',32")
p=p.replace("    if f[4]==254:",'''    if f[4]==254:
        cy,us,cfg=struct.unpack_from('<III',f,12)
        assert cfg&0x3fff==0x360f
        if hasattr(consume,'prev'):
            a,b=consume.prev
            ratio=((cy-a)&0xffffffff)/((us-b)&0xffffffff)
            assert abs(ratio-128)<.2
            if not hasattr(consume,'reported'):
                print('MHz',ratio,flush=True)
                consume.reported=True
        consume.prev=cy,us''')
(root/'check.py').write_text(p)
