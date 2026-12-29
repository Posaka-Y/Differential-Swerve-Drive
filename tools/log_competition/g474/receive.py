"""Trusted DEV7 evaluation fixture, terminal OFF only. No mode or arm messages."""
import json
import struct
import sys
import time
from pathlib import Path

SIZES = [200,128]+[75]*3+[19]*4+[59]*3

def unpack(data,prev,mixed):
    n=len(prev)
    if len(data)==n:
        return data
    if not (n+7)//8<=len(data)<n:
        raise ValueError("invalid length")
    pos=(n+7)//8
    out=bytearray(n)
    for i in range(n):
        if data[i//8]&(1<<(i%8)):
            if pos==len(data):
                raise ValueError("short mask")
            out[i]=data[pos]
            pos+=1
    if pos!=len(data):
        raise ValueError("invalid mask")
    if not mixed:
        return bytes(x^y for x,y in zip(prev,out))
    for i in [*range(0,10,2),*range(11,59,2)]:
        z=struct.unpack_from('<H',out,i)[0]
        base=struct.unpack_from('<H',prev,i)[0] if i<19 else (0 if i<27 else struct.unpack_from('<H',out,i-8)[0])
        struct.pack_into('<H',out,i,(base+((z>>1)^-(z&1)))&65535)
    out[10]=(out[10]+prev[10])&255
    return bytes(out)

class Check:
    def __init__(self,mode):
        self.mode=mode
        self.ref=Path('fixture.bin').read_bytes()
        self.pos=self.count=self.wire=0
        self.seq=[0]*12
        self.prev=[bytes(n) for n in SIZES]

    def feed(self,data):
        while data:
            h,n=data[:2]
            i=h&15
            if i!=self.ref[self.pos] or h>>4!=self.seq[i]%16 or n+2>len(data):
                raise ValueError(('order',self.count))
            if self.seq[i]%20==0 and n!=SIZES[i]:
                raise ValueError('missing key')
            x=unpack(data[2:2+n],self.prev[i],self.mode==2 and i>=9)
            if x!=self.ref[self.pos+1:self.pos+1+len(x)]:
                raise ValueError(('mismatch',self.count,i))
            self.prev[i]=x
            self.seq[i]+=1
            self.count+=1
            self.pos=(self.pos+2+len(x))%len(self.ref)
            self.wire+=n+2
            data=data[2+n:]

def measure(port,tag,boot,mode,seconds):
    import dsd_link as l
    decoder=l.Decoder()
    check=Check(mode)
    port.read_until(b'\0',4096)
    port.write(l.encode(1,41,l.LAYOUT[1].pack(0,0,0xcc9ba9fa,0,0)))
    start=time.monotonic()
    state=hello=stats=None
    last=begin=0
    rx=0
    elapsed=cycles=0
    while time.monotonic()-start<seconds+5:
        data=port.read(max(1,port.in_waiting))
        now=time.monotonic()
        if begin:
            rx+=len(data)
        for p in decoder.feed(data):
            if p.type==1 and p.seq==41:
                hello=l.LAYOUT[1].unpack(p.payload)
                if hello[:4]!=(1,tag,0xcc9ba9fa,boot):
                    raise ValueError(('identity',hello))
            elif p.type==128 and hello:
                state=l.LAYOUT[128].unpack(p.payload)[7:11]
                if state[0] or state[2]:
                    raise ValueError(('not OFF',state))
                last=now
            elif p.type==0x9a and begin:
                check.feed(p.payload)
            elif p.type==0x9b and begin:
                v=struct.unpack('<17I' if len(p.payload)==68 else '<15I',p.payload)
                if len(v)==17 and stats:
                    elapsed+=v[1]-stats[1]
                    cycles+=(v[14]-stats[14])&0xffffffff
                if v[0]!=mode or v[7] or (stats and v[12:14]!=stats[12:14]):
                    raise ValueError(('diagnostic',stats,v))
                stats=v
                if v[-1]:
                    if decoder.drops or v[2]!=seconds*1150 or v[2]!=check.count or now-last>.1:
                        raise ValueError(('incomplete',check.count,v,decoder.drops))
                    print(json.dumps(dict(stats=v,rx=rx,wall=now-begin,mhz=cycles/elapsed if elapsed else None,encoded=check.wire,verified=check.count,state=state)),flush=True)
                    return
        if decoder.drops or (last and now-last>.1):
            raise ValueError('receive fault')
        if not begin and now-start>.5 and last:
            print(json.dumps(dict(tag=hex(tag),boot=boot,epoch=hello[4],state=state)),flush=True)
            if mode<0:return
            if tag==0x9a5f9275 or mode not in (0,1,2) or not 1<=seconds<=60:
                raise ValueError('not a bench request')
            begin=now
            port.write(l.encode(0x39,42,struct.pack('<QII',boot,mode,seconds)))
    raise TimeoutError((hello,stats,check.count))

if __name__=='__main__':
    if sys.argv[1]=='offline':
        for mode in (0,1,2):
            c=Check(mode)
            c.feed(Path(f'test{mode}').read_bytes())
            assert c.count==4600
        print('offline OK')
    else:
        import serial,fcntl,termios
        with serial.Serial('/dev/dsd-central',115200,timeout=.01,exclusive=True,write_timeout=.1) as port:
            fcntl.ioctl(port,termios.TIOCEXCL)
            measure(port,int(sys.argv[1],16),*map(int,sys.argv[2:]))
