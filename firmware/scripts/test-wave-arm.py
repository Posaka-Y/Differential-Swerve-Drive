#!/usr/bin/env python3
"""Exercise the actual Cortex-M WAV1 handoff and SRAM worker against simulated peripherals.

Offline only. Requires Unicorn 2 and pyelftools. No probe or CAN device is opened.
Time is synthetic. Busy/status, CAN FIFOs and Flash rules below model only the
operations used by the updater. Hardware timing and optical output need a bench.
"""
import argparse
from collections import deque
from pathlib import Path
import struct
import zlib

from elftools.elf.elffile import ELFFile
from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_CODE,
                     UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_PROT_READ, UC_PROT_WRITE)
from unicorn.arm_const import (UC_CPU_ARM_CORTEX_M4, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_PRIMASK)

FLASH = 0x08000000
RAM = 0x20000000
CAN = 0x40006400
DWT = 0xe0001004
UID = bytes(range(1,13))
SESSION = 0x12345678
# name, unit, clock MHz, SRAM KiB, Flash KiB, UID address, app offset, META offset, commit
TARGET = {
    'led': ('led_can_f303',6,64,12,64,0x1ffff7ac,0x2000,0xf800,b'DSDLED01'),
    'odom': ('odom_can_f405',4,48,128,1024,0x1fff7a10,0x10000,0xc000,b'DSDODM01'),
    'drive': ('drive_rc_g474',2,16,96,512,0x1fff7590,0x40000,0x7e000,b'DSDAPP01'),
}


def symbols(path):
    with path.open('rb') as f:
        return {sym.name: sym['st_value'] for sym in ELFFile(f).get_section_by_name('.symtab').iter_symbols()}


def request(op,arg=0,payload=b'',session=SESSION):
    return struct.pack('<4sII16s4s',op,session,arg,payload,b'UPD1')


def wrap(data):
    return data+struct.pack('<I',zlib.crc32(data))[:3]


class Board:
    def __init__(self, build, name):
        app,self.node,self.mhz,ram_k,flash_k,self.uid_addr,offset,meta,self.magic = TARGET[name]
        self.name = name
        self.fd = name=='drive'
        self.flash_len = flash_k*1024
        self.base,self.meta = FLASH+offset,FLASH+meta
        self.end = RAM+ram_k*1024
        self.limit = 8192 if name=='led' else 65536
        self.fc = 0x40023c00 if name=='odom' else 0x40022000
        self.sr = self.fc+(16 if self.fd else 12)
        self.cr = self.sr+4
        self.rxreg = CAN+(0x90 if self.fd else 12)
        self.gpio = 0x40020018 if name=='odom' else 0x48000018
        self.app = (build/(app+'.bin')).read_bytes()
        self.worker = (build/(name+'_wave.bin')).read_bytes()
        self.syms = symbols(build/(app+'.elf'))
        self.ram_syms = symbols(build/(name+'_wave.elf'))
        self.rx,self.tx = deque(),[]
        self.cycles,self.busy,self.fault_on,self.error = 0,0,0,0
        self.erased,self.writes,self.lit,self.busy_lit = [],[],set(),set()
        self.ram_active,self.reset,self.waiting = False,False,False
        self.wdg_feeds = 0
        self.idle_poll = False
        self.cpu = u = Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
        for address,size in [(FLASH,self.flash_len),(RAM,ram_k*1024),(0x1fff7000,0x9000),
                             (0xe0000000,0x100000),(0x40000000,0x30000),(0x48000000,0x2000)]:
            u.mem_map(address,size)
        # Sentinels include every reserved page and the loader. Start with a valid app.
        u.mem_write(FLASH,b'\xa7'*self.flash_len)
        u.mem_write(self.base,self.app.ljust(self.limit,b'\xff'))
        u.mem_write(self.meta,self.record(self.app))
        u.mem_write(RAM,b'\xa5'*(self.end-RAM))
        u.mem_write(self.uid_addr,UID)
        self.original = bytes(u.mem_read(FLASH,self.flash_len))
        self.word(0xe0042000,dict(drive=0x469,led=0x438,odom=0x413)[name])
        self.word(dict(drive=0x1fff75e0,led=0x1ffff7cc,odom=0x1fff7a22)[name],flash_k)
        if name=='led':
            self.word(self.fc+28,0xffffff00)
            self.word(self.fc+32,0xffffffff)
        elif self.fd:
            self.word(self.fc+32,0x4100aa)
        else:
            self.word(self.fc+20,0x19aa20)
        u.hook_add(UC_HOOK_MEM_READ,self.read,begin=CAN,end=CAN+0x3ff)
        u.hook_add(UC_HOOK_MEM_READ,self.read,begin=self.fc,end=self.fc+0x40)
        u.hook_add(UC_HOOK_MEM_READ,self.read,begin=DWT,end=DWT)
        for lo,hi in [(0x40000000,0x4002ffff),(0x48000000,0x48001fff),(0xe0000000,0xe00fffff),
                      (FLASH,FLASH+self.flash_len-1)]:
            u.hook_add(UC_HOOK_MEM_WRITE,self.write,begin=lo,end=hi)
        entry = self.ram_syms['wave_main'] & ~1
        u.hook_add(UC_HOOK_CODE,self.entered,begin=entry,end=entry)

    def record(self,image):
        return struct.pack('<II8s',len(image),zlib.crc32(image),self.magic)

    def word(self,address,value=None):
        if value is None:
            return struct.unpack('<I',self.cpu.mem_read(address,4))[0]
        self.cpu.mem_write(address,struct.pack('<I',value))

    def entered(self,u,pc,size,_):
        assert u.mem_read(RAM,len(self.worker))==self.worker
        assert self.word(0xe000ed08)==RAM and u.reg_read(UC_ARM_REG_SP)==self.end
        assert u.reg_read(UC_ARM_REG_PRIMASK)==1 and self.word(0xe000e010)==0
        assert u.reg_read(UC_ARM_REG_R0)==SESSION and u.reg_read(UC_ARM_REG_R1)==self.node
        if self.fd:
            assert self.word(0x40006818)&1 and self.word(0x400068d0)==7
        if self.name=='led':
            assert self.word(0x48000018)==1<<23 and self.word(0x40020030)==0
        # A call back into any Flash instruction after this point is an error.
        u.mem_protect(FLASH,self.flash_len,UC_PROT_READ|UC_PROT_WRITE)
        self.ram_active=True

    def read(self,u,kind,addr,size,value,_):
        if addr==DWT:
            self.cycles=(self.cycles+8*self.mhz)&0xffffffff
            self.word(addr,self.cycles)
        elif addr==self.rxreg:
            if not self.rx:
                if self.idle_poll:
                    self.word(addr,0)
                    self.idle_poll=False
                    return
                self.waiting=True
                u.emu_stop()
                return
            self.word(addr,1)
            if self.fd:
                u.mem_write(0x4000a4b0,self.rx[0])
            else:
                u.mem_write(CAN+0x1b0,self.rx[0])
        elif addr==CAN+8 and not self.fd:
            self.word(addr,1<<26)
        elif addr==self.sr:
            self.word(addr,(1 if self.name=='led' else 65536) if self.busy else self.error)
            if self.busy:
                self.busy-=1
        elif self.fd and addr==self.fc+24:
            self.word(addr,0)

    def erase(self,ctrl):
        if self.fd:
            assert ctrl & (1<<11)
            addr=self.base+((ctrl>>3)&127)*2048
            count=2048
        elif self.name=='led':
            addr=self.word(self.fc+20)
            count=2048
        else:
            addr,count={3:(self.meta,16384),4:(self.base,65536)}[(ctrl>>3)&15]
        assert addr==self.meta or self.base<=addr<=self.base+self.limit-count
        assert addr%count==0
        self.erased.append((addr,count))
        self.cpu.mem_write(addr,b'\xff'*count)
        self.busy=128
        if len(self.erased)==self.fault_on:
            self.error=0x10

    def write(self,u,kind,addr,size,value,_):
        if addr==DWT:
            self.cycles=value
        elif addr==0xe000ed0c and value==0x05fa0004:
            self.reset=True
            u.emu_stop()
        elif addr==0x40003000:
            assert self.fd and value==0xaaaa
            self.wdg_feeds+=1
        elif addr==self.gpio and self.ram_active:
            self.word(addr-8,value&0xffff)
            self.port_a=value
            if self.name=='led':
                assert not (value & ~0x002c002c)
                mask=((value>>2)&3)|((value>>3)&4)
                self.sample(mask)
            else:
                assert not (value & ~0x00200020)
        elif addr==self.gpio+0x400 and self.ram_active:
            self.word(addr-8,value&0xffff)
            assert not (value & ~0x0c000c00)
            mask=(self.port_a>>5)&1
            mask |= ((value>>9)&6) if self.fd else (((value>>10)&2)|((value>>8)&4))
            self.sample(mask)
        elif addr==self.cr and value&2 and value&(65536 if self.fd or self.name=='odom' else 64):
            self.erase(value)
        elif FLASH<=addr<FLASH+self.flash_len:
            assert self.ram_active and (self.word(self.cr)&1)
            assert self.base<=addr<=self.base+self.limit-size or self.meta<=addr<=self.meta+16-size
            assert size==(2 if self.name=='led' else 4) and not addr%size
            assert u.mem_read(addr,size)==b'\xff'*size
            self.writes.append(addr)
            self.busy=2
        elif addr==CAN+0x94 and self.fd or addr==CAN+12 and not self.fd and value==32:
            self.rx.popleft()
        elif addr==CAN+0xcc and self.fd:
            assert self.word(0x4000a678)==(0x5d0+self.node)<<18 and value==1
            self.tx.append(bytes(u.mem_read(0x4000a680,32)))
        elif addr==CAN+0x180 and not self.fd:
            assert value==((0x6d0+self.node)<<21)|1
            self.tx.append(bytes(u.mem_read(CAN+0x188,8)))
        elif self.fd and addr==0x400068cc:
            raise AssertionError('unexpected motor transmission')

    def sample(self,mask):
        tick=self.cycles//(self.mhz*32)
        x=(tick//128)%256
        x=min(x,256-x)
        expected=sum(1<<i for i in range(3) if max(0,64-abs(x-i*64))**2>(tick%64)*64)
        assert mask==expected,(self.name,tick,mask,expected)
        self.lit.add(mask)
        if self.busy:
            self.busy_lit.add(mask)

    def run(self,start=None):
        self.waiting=False
        self.idle_poll=not self.rx
        self.cpu.emu_start((start or self.cpu.reg_read(UC_ARM_REG_PC))|1,FLASH+4,count=50000000)
        assert self.reset or self.waiting or self.cpu.reg_read(UC_ARM_REG_PC)==FLASH+4, hex(self.cpu.reg_read(UC_ARM_REG_PC))

    def launch(self,cmd=None):
        u=self.cpu
        cmd=cmd or request(b'WAVE',payload=UID+b'WAV1')
        u.mem_write(RAM+128,cmd)
        for reg,val in [(UC_ARM_REG_LR,FLASH+5),(UC_ARM_REG_SP,self.end),(UC_ARM_REG_R0,RAM+128),
                        (UC_ARM_REG_R1,self.uid_addr),(UC_ARM_REG_R2,self.node)]:
            u.reg_write(reg,val)
        self.run(self.syms['wave_request'])

    def send(self,packet,other=False,corrupt=False):
        node=self.node+int(other)
        self.tx.clear()
        if self.fd:
            self.rx.append(struct.pack('<II',(0x410+node)<<18,0x3d0000)+packet)
        else:
            buf=wrap(packet)
            if corrupt: buf=buf[:-1]+bytes([buf[-1]^1])
            for i in range(5):
                self.rx.append(struct.pack('<IIB',(0x6b0+node)<<21,8,0xe0+i)+buf[7*i:7*i+7])
        self.run()
        assert not self.rx
        if not self.tx: return
        if self.fd:
            reply,=self.tx
        else:
            assert [f[0] for f in self.tx]==list(range(0xe0,0xe5))
            joined=b''.join(f[1:] for f in self.tx)
            reply=joined[:32]
            assert wrap(reply)==joined
        magic,token,op,status,detail,uid=struct.unpack('<4sI4sII12s',reply)
        assert magic==b'UPA1' and token==SESSION and op==packet[:4] and uid==UID
        return status,detail

    def transfer(self,image):
        crc=zlib.crc32(image)
        assert self.send(request(b'BEGN',len(image),UID+struct.pack('<I',crc)))==(0,0)
        for offset in range(0,len(image),16):
            packet=request(b'DATA',offset,image[offset:offset+16].ljust(16,b'\xff'))
            expected=(0,min(offset+16,len(image)))
            assert self.send(packet)==expected
            if not offset: assert self.send(packet)==expected
        assert not self.erased and not self.writes
        return self.send(request(b'DONE',len(image)))

    def check(self):
        for cmd in (request(b'WAVE',payload=bytes(12)+b'WAV1'),request(b'WAVE',payload=UID),
                    request(b'WAVE',1,UID+b'WAV1'),request(b'WAVE',payload=UID+b'WAV1',session=0)):
            self.launch(cmd)
            assert not self.ram_active and not self.reset
        self.launch()
        assert self.ram_active and self.waiting
        for tick in (0,8192,16384,24576,32768):
            self.cycles=tick*32*self.mhz
            self.run()
        assert {1,2,4} <= self.lit
        assert self.send(request(b'INFO'),other=True) is None
        assert self.send(request(b'INFO',session=SESSION+1)) is None
        if not self.fd: assert self.send(request(b'INFO'),corrupt=True) is None
        assert self.send(request(b'INFO'))==(0,2)
        assert self.send(request(b'BEGN',700,bytes(16)))[0]==2
        assert self.send(request(b'BEGN',self.limit+1,UID))[0]==3
        assert self.send(request(b'RUN!',len(self.app),UID))[0]==4
        crc=zlib.crc32(self.app)
        assert self.transfer(self.app)==(0,crc)
        before_count=len(self.writes)
        self.cycles+=6100000*self.mhz
        assert self.send(request(b'DONE',len(self.app)))==(0,crc)
        assert before_count==len(self.writes)
        status,report=self.send(request(b'INFO',1))
        assert status==0 and (report&63)==63 and report>>16 and report&0xfc0
        print(self.name, 'GPIO report',hex(report))
        assert self.busy_lit and self.erased[0][0]==self.meta
        assert self.writes[-1]==self.meta+(14 if self.name=='led' else 12)
        expected=bytearray(self.original)
        for addr,count in self.erased:
            expected[addr-FLASH:addr-FLASH+count]=b'\xff'*count
        expected[self.base-FLASH:self.base-FLASH+len(self.app)]=self.app
        expected[self.meta-FLASH:self.meta-FLASH+16]=self.record(self.app)
        assert self.cpu.mem_read(FLASH,self.flash_len)==expected
        assert self.send(request(b'RUN!',len(self.app),UID)) is None and self.reset
        assert not self.fd or self.wdg_feeds>0
        space=self.end-self.ram_syms['_ebss']
        print(self.name, 'OK, RAM worker',len(self.worker),'B, stack budget',space,
              'B, image',len(self.app),'B, erase operations',len(self.erased),'busy masks',sorted(self.busy_lit))


def failures(build,name):
    b=Board(build,name)
    b.launch()
    assert b.send(request(b'BEGN',700,UID))==(0,0)
    assert b.send(request(b'DATA',0,bytes(16)))==(0,16)
    b.cycles+=5100000*b.mhz
    b.run()
    assert b.reset and not b.erased and not b.writes
    assert b.cpu.mem_read(FLASH,b.flash_len)==b.original
    b=Board(build,name)
    b.launch()
    assert b.transfer(b.app[:512]+bytes(16)+b.app[528:]) [0]==7
    assert not b.erased and not b.writes
    b=Board(build,name)
    b.launch()
    b.fault_on=2
    assert b.transfer(b.app)[0]==8
    assert b.cpu.mem_read(b.meta,16)==b'\xff'*16 and not b.writes
    print(name, 'timeout, wrong marker, Flash fault OK')


def main():
    if not __debug__: raise RuntimeError('run without -O')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build',type=Path)
    parser.add_argument('--board',choices=list(TARGET))
    args=parser.parse_args()
    for name in ([args.board] if args.board else TARGET):
        Board(args.build,name).check()
        failures(args.build,name)


if __name__=='__main__':
    main()
