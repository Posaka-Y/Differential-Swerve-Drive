"""Read-only replay of the return-to-rest criterion. No serial or controller input."""
from pathlib import Path
import json
import math
import sys
import struct

from mcap.reader import make_reader
from tools.current_size import records
from tools.usb_margin import Decoder, reads, summary


def report(folder):
    path=next((folder/'bag').glob('*.mcap'))
    with path.open('rb') as f:
        rows=[json.loads(m.data[8:].rstrip(b'\0')) for _,_,m in
              make_reader(f).iter_messages(topics=['/trial/sample'])]
    stop=next(s for s in rows if s['first_stop'])
    at=stop['odometry'][0]
    print('stop',stop['first_stop'],'stamp',at,'speed',math.hypot(*stop['odometry'][4:6]),
          'yaw_rate',stop['odometry'][6],'wheel_rpm',stop['drive'][4:7])
    prior=next(x for x in rows if x['phase']=='home')
    print('after home s',stop['t']-prior['t'])
    dec=Decoder()
    periods=[]
    work=[]
    targets=[]
    motor=[]
    for _,data in reads(path):
        for packet in dec.feed(data):
            for k,x in records(packet):
                if k in (0x91,0x95) and x[30 if k==0x95 else 54]:
                    t=struct.unpack_from('<Q',x)[0]
                    interval,cost=struct.unpack_from('<HH' if k==0x95 else '<II',x,20)
                    periods.append(interval)
                    work.append(cost)
                    if -650000<=t-at<=245000:
                        w=struct.unpack_from('<5i4I3i',x,104) if k==0x91 else struct.unpack_from('<5iI2i',x,64)
                        targets.append((w[0],w[3],w[-3 if k==0x91 else -2],w[-1]))
                if k==0x92 and x[8:11]==bytes([0xa2,5,64]):
                    if -450000<=struct.unpack_from('<Q',x)[0]-at<=200000:
                        motor.append(struct.unpack_from('<IIff6h2H8B6h4H2BH',x,11))
    print('period us',summary(periods),'cost us',summary(work))
    print('ID2 target_mdeg,target_mrpm,measured_mdeg,measured_mrpm',
          [(min(col),max(col)) for col in zip(*targets)])
    print('ID2 drive_ms,cmd1,cmd2,rotor2,steer_i,drive_i',
          [(r[0],r[4],r[5],r[9],r[21],r[24]) for r in motor[::4]])


if __name__=='__main__':
    report(Path(sys.argv[1]))
