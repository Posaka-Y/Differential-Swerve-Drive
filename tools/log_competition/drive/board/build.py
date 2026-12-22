"""Rebuild the deployed app first, then instrument a private copy for the unpowered ID1 test."""
from pathlib import Path
import hashlib,os,shutil,struct,subprocess,sys,tempfile
src=Path(sys.argv[1]).resolve()
here=Path(__file__).resolve().parent
root=Path(tempfile.mkdtemp(dir='firmware/build',prefix='drive-compare-')).resolve()
print(root,flush=True)
for name in ['canonical','src','include','linker','upper_body']:
    shutil.copytree(src/'firmware'/name,root/'firmware'/name)
shutil.copytree(src/'central_firmware/include',root/'central_firmware/include')
work=root/'firmware/canonical'
def build():
    subprocess.run(['bash','build_all_arm.sh','--can-apps'],cwd=work,check=True)
    return (work/'../build/canonical-can/drive_v3_can_g474.bin').read_bytes()
old=build()
if hashlib.sha256(old).hexdigest()!='7933505c634e4ef0318c2d93215565fb7a5ebf323f1c971bbe50cb92e8fbe1b3':
    raise ValueError('DEV4 mismatch')
(root/'original.bin').write_bytes(old)
data=Path(sys.argv[2]).read_bytes()
assert len(data)==1086*88
data=data[:362*88]
(root/'fixture.bin').write_bytes(data)
rows=[','.join(map(str,x)) for x in struct.iter_unpack('<44H',data)]
(work/'fixture.h').write_text('static const uint16_t fixture[362][44]={\n{'+ '},\n{'.join(rows)+'}};\n')
shutil.copy(here/'eval.h',work)
for mode in ('FIRST','RPM'):
    (work/(mode+'.c')).write_text('#define MCU\n#define MODE '+mode+'\n#define encode '+mode.lower()+'_encode\n'+(here.parent/'codec.c').read_text())
def edit(name,old,new):
    p=work/name
    s=p.read_text()
    assert s.count(old)==1
    p.write_text(s.replace(old,new))
edit('build_all_arm.sh','STM32G474RE_V3_CAN drive_v3_{app,main}.c','STM32G474RE_V3_CAN drive_v3_{app,main}.c FIRST.c RPM.c')
name='drive_v3_main.c'
edit(name,'    // Cancel any previous demand','    if(m1 || m2)return false;\n    // Cancel any previous demand')
edit(name,'static current_burst_t burst;','#include "eval.h"\nstatic current_burst_t burst;')
edit(name,'if (drive_update_idle(&app)) burst_arm(&burst,f.data);','''if (drive_update_idle(&app) && id==1 && !started && !selftest && m.calibrated &&
                    ms>500 && !seen[0] && !seen[1] && !app.errors && !app.estop)started=true;''')
edit(name,'} else if (!selftest || f.id==V2_ESTOP)','} else if (f.id==V2_ESTOP)')
edit(name,'        drive_watchdog_feed();','        measure(ms,start,period,&app);\n        drive_watchdog_feed();')
new=build()
(root/'bench.bin').write_bytes(new)
print('tag',hex(struct.unpack_from('<I',new,540)[0]))
