"""Sequential host roundtrip and ARM binary cross-check, no device access."""
import argparse
import random
import struct
import subprocess
from pathlib import Path
from statistics import mean

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1
from tools.usb_margin import summary


def arm_check(exe, data, encoded):
    uc=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
    rom,ram=0x8040000,0x20000000
    uc.mem_map(rom,4096)
    uc.mem_map(ram,4096)
    uc.mem_write(rom,exe.with_suffix('.bin').read_bytes())
    symbols=subprocess.check_output(["tmp/arm-toolchain/usr/bin/arm-none-eabi-nm",exe.with_suffix(".elf")],text=True)
    entry=next(int(line.split()[0],16) for line in symbols.splitlines() if line.endswith(" T encode"))
    counts=[]
    def count(*_):
        counts[-1]+=1
    uc.hook_add(UC_HOOK_CODE,count)
    for i in range(0,len(encoded),1):
        counts.append(0)
        uc.mem_write(ram,data[i*88:i*88+88])
        for reg,v in [(UC_ARM_REG_SP,ram+4096),(UC_ARM_REG_LR,rom+2049),
                      (UC_ARM_REG_R0,ram),(UC_ARM_REG_R1,ram+256)]:
            uc.reg_write(reg,v)
        uc.emu_start(entry+1,rom+2048,count=50000)
        n=uc.reg_read(UC_ARM_REG_R0)
        assert n==len(encoded[i]) and uc.mem_read(ram+256,n)==encoded[i]
    return summary(counts)


def wire(n):
    # One byte describes true length. Separate CAN IDs for head/tail,
    # 2-byte fragment identification for each half of a split block.
    dlc=tuple(range(1,9))+(12,16,20,24,32,48,64)
    if n<=63:
        return next(x for x in dlc if x>=n+1)
    return 64+next(x for x in dlc if x>=n-61+2)


def compare(exe,name,data):
    result=subprocess.check_output([exe],input=data)
    encoded=[]
    i=0
    while i<len(result):
        n=result[i]
        assert 0<n<=88 and i+1+n<=len(result)
        encoded.append(result[i+1:i+n+1])
        i+=n+1
    assert len(encoded)*88==len(data)
    lengths=list(map(len,encoded))
    single=sum(n<=63 for n in lengths)/len(lengths)
    print(name,exe.name,round(mean(lengths),2),max(lengths),round(single*100,2),
          round(mean(map(wire,lengths))*0.6,3),round(600*(2-single),1),end=' ')
    print("plus13B",round(100*sum(n+13<=63 for n in lengths)/len(lengths),2),round(mean(wire(n+13) for n in lengths)*0.6,3),end=" ")
    if name=="noise4":
        print(arm_check(exe,data,encoded),end='')
    print(flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',default='firmware/build/drive-codecs',type=Path)
    p.add_argument('--data',default='.local/drive-codecs',type=Path)
    args=p.parse_args()
    rng=random.Random(1)
    stress=b''.join(struct.pack('<44H',*(rng.randrange(8192 if i>=4 and (i-4)%8>=6 else 65536)
                                          for i in range(44))) for _ in range(500))
    for name in ('measured50','interp','noise4','noise16','random'):
        data=stress if name=='random' else (args.data/name).read_bytes()
        for m in ('RAW','FIRST','SECOND','RPM','RICE','FIXED'):
            compare(args.out/m,name,data)
