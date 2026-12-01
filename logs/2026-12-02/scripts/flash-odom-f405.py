"""Guarded F405 write: identity + full backup, sector 0 only, full readback, then run."""
import hashlib,json,os,struct,subprocess,sys
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];O=ROOT/'.local/toolchains/openocd'
img=Path(sys.argv[1]).resolve();image=img.read_bytes();tag=0x6cdf7b4e;expect_tag=0x4d284207
assert struct.pack('<I',tag) in image and len(image)<=16384
out=ROOT/'.local/firmware/deployments'/f'{datetime.now():%Y-%m-%d}_odom-f405'/f'{datetime.now():%H%M%S}';out.mkdir(parents=True)
def ocd(cmds,log):
    a=[str(O/'usr/bin/openocd'),'-s',str(O/'usr/share/openocd/scripts'),'-f','interface/stlink.cfg','-c','transport select hla_swd','-f','target/stm32f4x.cfg','-c','adapter speed 1000','-c','reset_config none']
    for c in cmds:a+=['-c',c]
    r=subprocess.run(a,env=dict(os.environ,LD_LIBRARY_PATH=str(O/'usr/lib/x86_64-linux-gnu')),capture_output=True,text=True,timeout=240)
    (out/log).write_text(r.stdout+r.stderr)
    if r.returncode:raise SystemExit(f'OpenOCD failed, see {out/log}')
    return r.stdout+r.stderr
def word(t,a):
    for l in t.splitlines():
        if l.startswith(f'0x{a:08x}:'):return int(l.split(':')[1].split()[0],16)
    raise SystemExit(f'no word {a:08x}')
t=ocd(['init','halt','mdw 0xe0042000','mdh 0x1fff7a22','mdw 0x20000010',f'dump_image {out}/before.bin 0x08000000 0x100000','resume','shutdown'],'identity-backup.log')
ids=dict(idcode=hex(word(t,0xe0042000)&0xfff),flash_kib=word(t,0x1fff7a22)&0xffff,tag=hex(word(t,0x20000010)));print(ids)
old=(out/'before.bin').read_bytes()
if ids!=dict(idcode='0x413',flash_kib=1024,tag=hex(expect_tag)) or len(old)!=1<<20:raise SystemExit('identity mismatch; nothing written')
ocd(['init','reset init',f'flash write_image erase {img} 0x08000000 bin',f'verify_image {img} 0x08000000 bin',f'dump_image {out}/after.bin 0x08000000 0x100000','reset run','shutdown'],'write.log')
new=(out/'after.bin').read_bytes();n=len(image)
c=dict(image_equal=new[:n]==image,tail_erased=all(x==255 for x in new[n:16384]),outside_sector0_unchanged=new[16384:]==old[16384:])
json.dump(dict(ids=ids,image=hashlib.sha256(image).hexdigest(),checks=c,before=hashlib.sha256(old).hexdigest(),after=hashlib.sha256(new).hexdigest()),(out/'record.json').open('w'),indent=1)
print(c,out)
if not all(c.values()):raise SystemExit('READBACK MISMATCH')
