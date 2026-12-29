"""Compare a single-boot DEV7 format bag using the output-permitted flag."""
import json
import struct
import sys
from pathlib import Path
from statistics import mean

from tools.current_size import records
from tools.usb_margin import Decoder, reads, summary


def report(folder):
    dec=Decoder()
    ticks=[]
    motors=[[] for _ in range(3)]
    status=[]
    links=[]
    for _,data in reads(next((folder/'bag').glob('*.mcap'))):
        for p in dec.feed(data):
            for kind,d in records(p):
                if kind in (0x91,0x95):
                    short=kind==0x95
                    if d[30 if short else 54]:
                        ticks.append(struct.unpack_from('<HH' if short else '<II',d,20))
                if kind==0x96:
                    status.append(struct.unpack('<Q6I',d))
                if kind==0x8a:
                    links.append(struct.unpack_from('<4I',d,8))
                if kind==0x92 and len(d)==75:
                    i=struct.unpack_from('<H',d,8)[0]-0x5a1
                    if 0<=i<3 and d[71]&1:
                        motors[i].append(struct.unpack_from('<4H',d,63)+(d[72],))
    print(folder.name,'decode errors',dec.drops,'diag',status[0],status[-1],'max gap',max(b[0]-a[0] for a,b in zip(status,status[1:])))
    print('rx/gaps',links[0],links[-1])
    for label,rows in zip(('central','id1','id2','id3'),[ticks]+motors):
        print(label,end=' ')
        for col in list(zip(*rows))[:2]:
            print(round(mean(col),2),summary(col),sorted(col)[int(.99*len(col))],end=' ')
        print(rows[0][2:],rows[-1][2:],sum(bool(r[4]&48) for r in rows if len(r)>4))
    windows=[w for x in json.loads((folder/'burst_check.json').read_text()).values() for w in x['windows']]
    for key in ('command','feedback'):
        samples=[w['valid'][key+str(i)] for w in windows for i in (1,2)]
        print(key,sum(samples),min(samples),max(samples),'dupes',sum(w['duplicates'] for w in windows))
    print(json.loads((folder/'score.json').read_text())['lidar_delta_mm_deg'])


if __name__=='__main__':
    for path in sys.argv[1:]:
        report(Path(path))
