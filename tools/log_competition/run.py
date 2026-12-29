"""Run only after parallel compilation. No serial or ROS access."""
import argparse
import os
import random
import subprocess
from pathlib import Path

from tools.current_size import records
from tools.usb_margin import Decoder, reads

SIZES = [200,128]+[75]*3+[19]*4+[59]*3
METHODS = 'raw delta bitpack xorvar mask rle rice lz4 hybrid mixed'.split()
IDS = [0x5a1,0x5a2,0x5a3,0x376,0x377,0x378,0x379,0x5b1,0x5b2,0x5b3]


def extract(path, active):
    decoder = Decoder()
    streams = []
    data = bytearray()
    enabled = False
    for _, raw in reads(path):
        for packet in decoder.feed(raw):
            for k, payload in records(packet):
                if k == 0x92:
                    idx = 2 + IDS.index(int.from_bytes(payload[8:10], 'little'))
                elif k in (0x91, 0x95):
                    idx = int(k == 0x95)
                else:
                    continue
                if idx < 2:
                    enabled = bool(payload[54 if idx == 0 else 30])
                if active and not enabled and idx < 9:
                    continue
                assert len(payload) == SIZES[idx]
                streams.append(idx)
                data.append(idx)
                data.extend(payload)
    assert not decoder.drops and set(streams) == set(range(12))
    return streams, data


def replay(sizes):
    # 20 second steady schedule. All sizes include stream tag and length.
    pos = [0]*12
    queued = sent = age = 0
    for ms in range(20000):
        batch = []
        if ms%5 == 0:
            batch.append(int(ms%20 != 0))
        for i, phase in enumerate((1,7,13,1,3,5,11)):
            if ms%20 == phase:
                batch.append(i+2)
        if ms%5 in (1,2,3):
            batch.append(8+ms%5)
        for i in batch:
            n = sizes[i][pos[i]%len(sizes[i])]
            pos[i] += 1
            if queued+n > 240:
                sent += queued+12
                queued = 0
            if not queued:
                age = ms
            queued += n
        if queued and (queued >= 180 or ms-age >= 2):
            sent += queued+12
            queued = 0
    return (sent+(queued+12 if queued else 0))/20+19515


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('bag', type=Path)
    ap.add_argument('--out',type=Path,default=Path('.local/log_competition'))
    ap.add_argument('--active', action='store_true')
    args = ap.parse_args()
    streams, data = extract(args.bag, args.active)
    print('counts', [streams.count(i) for i in range(12)])
    rng = random.Random(42)
    stress = b''.join(bytes([i])+x for i,n in enumerate(SIZES)
                      for _ in range(30) for x in (bytes(n), bytes([255])*n, rng.randbytes(n)))
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    print('method enc_ns dec_ns state_B mean_record_B_by_class(w/header) grouped_Bps single_Bps raw_current_Bps')
    results = {}
    for method in METHODS:
        exe = args.out/method
        subprocess.run([exe],input=stress,check=True,stdout=subprocess.DEVNULL)
        output = subprocess.check_output([exe],input=data)
        timing, lengths = output.split(b'\n',1)
        assert len(lengths) == len(streams)
        sizes = [[] for _ in SIZES]
        for i,n in zip(streams,lengths):
            assert 0 < n <= SIZES[i]
            sizes[i].append(n+2)
        results[method] = sizes
        report(method,timing.decode(),sizes)
    winners = [min(METHODS,key=lambda m:sum(results[m][i])) for i in range(12)]
    print('per-stream best (post hoc)', winners)
    report('oracle','- - -',[results[m][i] for i,m in enumerate(winners)])


def report(name,timing,sizes):
    means = [sum(a)/len(a) for a in sizes]
    grouped = [sum(means[a:b])/(b-a) for a,b in [(0,1),(1,2),(2,5),(5,9),(9,12)]]
    single = sum((x+10)*hz for x,hz in zip(means,[50,150]+[50]*7+[200]*3))+19515
    print(name,timing,*(round(v,2) for v in grouped),round(replay(sizes)),round(single),round(replay(sizes[:9]+[[61]]*3)),flush=True)


if __name__ == '__main__':
    main()
