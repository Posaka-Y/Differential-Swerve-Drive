"""Only build on the verified 128 MHz motion sources. No device access."""
import hashlib,os,shutil,subprocess,sys,tempfile
from pathlib import Path
src=Path(sys.argv[1])
here=Path(__file__).resolve().parent
root=Path(tempfile.mkdtemp(prefix='fullrate-',dir='firmware/build')).resolve()
print(root,flush=True)
for folder in ['firmware','central_firmware']:
    shutil.copytree(src/folder,root/folder,ignore=shutil.ignore_patterns('build'))
work=root/'firmware/canonical'
def build():
    subprocess.run(['bash','build_central_usb.sh',str(Path(sys.argv[2]).resolve()),'--can-relay'],cwd=work,check=True)
build()
for name,sha in [('canonical-relay/central_v3_g474','c467561a15a517aed1ba354b263e2c7255321da68668a5ce177a883493adccc0'),('canonical-can/drive_v3_can_g474','51f3348664489db980368d673d5beb52954ef7c7a5640d2be17d0b9a52f0bee1')]:
    if hashlib.sha256((root/'firmware/build'/(name+'.bin')).read_bytes()).hexdigest()!=sha:
        raise ValueError('base mismatch')
def edit(name,old,new):
    p=work/name
    s=p.read_text()
    if s.count(old)!=1:raise ValueError(old)
    p.write_text(s.replace(old,new))
shutil.copy(here/'fullrate.h',work)
(work/'first.c').write_text('#define MCU\n#define MODE FIRST\n#define encode full_encode\n'+(here.parent/'log_competition/drive/codec.c').read_text())
edit('build_all_arm.sh','STM32G474RE_V3_CAN drive_v3_{app,main}.c','STM32G474RE_V3_CAN drive_v3_{app,main}.c first.c')
d='drive_v3_main.c'
edit(d,'static current_burst_t burst;','''#include "fullrate.h"
static FullLog full;
static current_burst_t burst;''')
edit(d,'trace.bus=(burst.missed ? 16 : 0) | (burst.discontinuities ? 32 : 0) |',
     'trace.bus=((burst.missed || full.missed) ? 16 : 0) | ((burst.discontinuities || full.gaps) ? 32 : 0) |')
edit(d,'                burst_sample(&burst,last,applied,moving,values,fresh,sent);','''                if(full.enabled)
                    full_sample(&full,last,applied,values,m.rpm1,m.rpm2,trace.rotor_angle,fresh,sent);
                else burst_sample(&burst,last,applied,moving,values,fresh,sent);'''.replace('trace.rotor_angle','angles'))
edit(d,'                if(full.enabled)','''                uint16_t angles[]={trace.rotor_angle[0],trace.rotor_angle[1]};
                if(full.enabled)''')
edit(d,'''            if (f.id==BURST_ARM && f.dlc==sizeof(burst_arm_t)) {
                if (drive_update_idle(&app)) burst_arm(&burst,f.data);''','''            if (f.id==BURST_ARM && (f.dlc==16 || (f.dlc==20 && !memcmp(f.data+16,"FR01",4)))) {
                if (drive_update_idle(&app) && !burst.active) {
                    burst_arm(&burst,f.data);
                    full_arm(&full,f.dlc==20);
                }''')
edit(d,'            if (burst.fill && burst.remaining) burst_finish(&burst);','''            if(full.enabled){ full_finish(&full); full.ending=true; }
            else if (burst.fill && burst.remaining) burst_finish(&burst);''')
edit(d,'        // At most one low-priority frame per 10 ms. Never enqueue behind','''        // Never wait for telemetry. Spare slots recover skipped blocks/fragments.
        const unsigned slot=ms%5;
        if(full.enabled && slot>=1 && slot<=3 && ms!=last_info && !(FDCAN1->TXBRP) &&
           (slot==1u+id%3 || full.used>=2 || full.tail_size || full.ending))
            full_poll(&full,id,send);
        // At most one low-priority frame per 10 ms. Never enqueue behind''')
c='central_v3_app.cpp'
edit(c,'            if (p.header.type==TRACE_STARTS) {','''            if (p.header.type==0x19) {
                burst_arm_t target{};
                if (trace_enabled && !grouped && p.read(target) && target.central_boot==boot &&
                    target.epoch && target.epoch==op.epoch+1 && !op.prepare_requested &&
                    op.state==OperationState::Off && !op.motor_power_enable && !op.output_permitted &&
                    io.estop_ok()){
                    uint8_t wire[20]; memcpy(wire,&target,16); memcpy(wire+16,"FR01",4);
                    if(io.can3(BURST_ARM,wire,sizeof wire))grouped=true;
                }
                continue;
            }
            if (p.header.type==TRACE_STARTS) {''')
edit(c,'    if (id>BURST_DATA &&','''    if (((id>=0x5e1 && id<=0x5e3) && (len==24 || len==32 || len==48 || len==64)) ||
        (id>=0x5f1 && id<=0x5f3 && len==32)) {
        if(grouped)trace_can(us,id,data,len);
        return;
    }
    if (id>BURST_DATA &&''')
build()
