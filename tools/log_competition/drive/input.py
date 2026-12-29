"""DEV4 records. Never treat the interpolated rotor samples as measurements."""
import argparse
import random
import struct
from bisect import bisect_right
from pathlib import Path

from tools.current_size import records
from tools.usb_margin import Decoder, reads, summary


def extract(path):
    dec = Decoder()
    units = [([], []) for _ in range(3)]
    for _, data in reads(path):
        for p in dec.feed(data):
            for k, d in records(p):
                if k != 0x92:
                    continue
                _, ident, n = struct.unpack_from('<QHB', d)
                if 0x5a1 <= ident <= 0x5a3 and n == 64:
                    units[ident-0x5a1][0].append(struct.unpack('<IIff6h2H8B6h4H2BH', d[11:]))
                if 0x5b1 <= ident <= 0x5b3 and n == 48:
                    units[ident-0x5b1][1].append(struct.unpack('<IHH20h', d[11:]))
    if dec.drops:
        raise ValueError('bad wire data')
    return units


def rotor(rows, times, t, noise, rng):
    i = bisect_right(times, t)
    if not 0 < i < len(rows) or times[i]-times[i-1] > 100:
        raise ValueError('unbracketed rotor sample')
    a,b = rows[i-1],rows[i]
    dt = b[0]-a[0]
    u = (t-a[0])/dt
    rpm, angle = [], []
    for j in (8,9):
        v = a[j]*(1-u)+b[j]*u
        rpm.append(round(v)+rng.randint(-noise,noise))
        # Choose the revolution count nearest the integrated endpoint speeds.
        delta = b[j+2]-a[j+2]
        expected = (a[j]+b[j])*dt*8192/120000
        travel = delta+8192*round((expected-delta)/8192)
        err = rng.randint(-noise,noise)
        angle.append((round(a[j+2]+travel*u)+err)%8192)
    return rpm+angle


def block(meta, rows):
    return struct.pack('<IHH40H', *meta, *(v&65535 for r in rows for v in r))


def make(path, out):
    rng = random.Random(42)
    cases = {k:bytearray() for k in ('measured50','interp','noise4','noise16')}
    for uid,(rows,bursts) in enumerate(extract(path),1):
        active = [r for r in rows if r[-3]&1]
        times = [r[0] for r in rows]
        assert all(a<b for a,b in zip(times,times[1:]))
        print(uid, 'samples',len(active),'period',summary([r[-7] for r in active]),
              'work',summary([r[-6] for r in active]), 'tx/missed',[(rows[0][k],rows[-1][k]) for k in (-5,-4)],
              'burst',len(bursts),'overflow/gap',sum(bool(r[-2]&48) for r in rows))
        for i in range(0,len(active)-4,5):
            chunk = active[i:i+5]
            if chunk[-1][0]-chunk[0][0]==80:
                cases['measured50']+=block((chunk[0][0],chunk[0][1]&65535,0),[r[4:12] for r in chunk])
        for b in bursts:
            for name,noise in [('interp',0),('noise4',4),('noise16',16)]:
                samples = [list(b[3+4*i:7+4*i])+rotor(rows,times,b[0]+i,noise,rng) for i in range(5)]
                cases[name]+=block(b[:3],samples)
    for k,v in cases.items():
        print(k,len(v)//88)
        (out/k).write_bytes(v)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('bag',type=Path)
    ap.add_argument('out',type=Path)
    a=ap.parse_args()
    make(a.bag,a.out)
