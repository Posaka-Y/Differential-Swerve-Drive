"""Collect ID1 bench output and independently invert each 5-ms block."""
import sys,struct,time,json
from pathlib import Path


def inverse(data,mode):
    if len(data)==88:
        return data
    if len(data)<29 or data[24] not in (1,3) or data[24]!=mode:
        raise ValueError('wrong codec')
    v=list(struct.unpack('<8H',data[8:24]))
    bits=int.from_bytes(data[29:],'little')
    pos=0
    for t in range(4):
        v.extend([0]*8)
    for j in range(8):
        width=(data[25+j//2]>>(4*(j%2)))&15
        for t in range(1,5):
            z=(bits>>pos)&((1<<width)-1)
            pos+=width
            k=(t-1)*8+j
            base=v[k]
            if j>=6 and mode==3:
                rpm=(v[k-2]+32768)%65536-32768
                base+=int(rpm*8192/60000)
            v[k+8]=(base+((z>>1)^-(z&1)))%(8192 if j>=6 else 65536)
    assert (pos+7)//8==len(data)-29
    return data[:8]+struct.pack('<40H',*v)


def verify(data):
    fixture=Path('fixture.bin').read_bytes()
    assert len(data)==2175*48
    for i in range(3):
        stats=struct.unpack_from('<10I',data,i*48+8)
        assert stats[0]==3620 and not stats[8]
        print(json.dumps(dict(mode=i,stats=stats,mean=stats[1]/3620,work=stats[-1]/18100)))
    for m in range(2):
        sizes=[]
        for i in range(362):
            block=bytearray()
            for part in range(3):
                p=(3+(m*362+i)*3+part)*48
                assert struct.unpack_from('<4sBBH',data,p)==(b'DCB1',3+m,40*part,i)
                block.extend(data[p+8:p+48])
            n=block[0]
            assert 0<n<=88
            assert inverse(block[1:1+n],1+2*m)==fixture[88*i:88*i+88]
            sizes.append(n)
        print(json.dumps(dict(codec=m,verified=len(sizes),avg=sum(sizes)/362,peak=max(sizes),
                              split=sum(n>63 for n in sizes))))


def collect(tag,boot):
    import serial,fcntl,termios
    from tools.link import dsd_link as l
    decoder=l.Decoder()
    with serial.Serial('/dev/dsd-central',115200,timeout=.01,write_timeout=.1,exclusive=True) as port:
        fcntl.ioctl(port,termios.TIOCEXCL)
        port.read_until(b'\0',4096)
        hello=l.encode(1,41,l.LAYOUT[1].pack(0,0,0xcc9ba9fa,0,0))
        port.write(hello)
        t=time.monotonic()
        ready=peer=started=False
        last=0
        data=bytearray()
        previous=diag=None
        try:
            while time.monotonic()-t<100:
                now=time.monotonic()
                for p in decoder.feed(port.read(max(1,port.in_waiting))):
                    if p.type==1:
                        h=l.LAYOUT[1].unpack(p.payload)
                        if h!=(1,0x9a5f9275,0xcc9ba9fa,29,0):raise ValueError('central changed')
                        ready=True
                    if p.type==128 and ready:
                        state=l.LAYOUT[128].unpack(p.payload)
                        if state[7] or state[9]:raise ValueError('not off')
                        last=now
                    if p.type==134 and ready:
                        v=l.LAYOUT[134].unpack(p.payload)
                        if v[1]!=boot or v[5]!=tag:raise ValueError(('drive changed',v[1],hex(v[5])))
                        peer=True
                    if not started:continue
                    if p.type==0x96:
                        row=struct.unpack('<Q6I',p.payload)
                        if diag is None:diag=row
                        if row[3:6]!=diag[3:6]:raise ValueError(('trace drops',diag,row))
                    if p.type==0x94:
                        d=p.payload
                        while d:
                            k,n=d[:2]
                            assert n and len(d)>=n+2
                            if k==0x92:previous=consume(d[2:n+2],data,previous)
                            d=d[n+2:]
                    if p.type==0x92:previous=consume(p.payload,data,previous)
                if decoder.drops or (last and now-last>.1):raise RuntimeError('wire error')
                if ready and peer and last and not started and now-t>.7:
                    port.write(l.encode(0x17,42,struct.pack('<Q',29))+l.encode(0x18,43,struct.pack('<QQ',29,1)))
                    started=True
                if len(data)>=2175*48:
                    print('trace counters',diag,flush=True)
                    return data
                if now-t>4 and previous is None:raise TimeoutError(('no progress',ready,peer,diag))
            raise TimeoutError(len(data))
        finally:
            if last and time.monotonic()-last<.1:port.write(hello)
            Path('capture.bin').write_bytes(data)


def consume(d,data,previous):
    if len(d)!=59 or d[8:11]!=b'\xb1\x05\x30':return previous
    f=d[11:]
    if f[:4]!=b'DCB1':raise ValueError('unexpected type')
    if f[4]==254:
        tick=struct.unpack_from('<I',f,8)[0]
        if previous is None or previous//10000!=tick//10000:print('tick',tick,flush=True)
        return tick
    data.extend(f)
    if len(data)%(48*500)==0:print('fragments',len(data)//48,flush=True)
    return previous


if __name__=='__main__':
    if not __debug__:raise RuntimeError('requires assertions')
    verify(Path(sys.argv[1]).read_bytes() if len(sys.argv)==2 else collect(int(sys.argv[1],16),int(sys.argv[2])))
