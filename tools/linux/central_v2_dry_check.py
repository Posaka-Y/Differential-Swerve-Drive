#!/usr/bin/env python3
"""Excitation-off check: 3 units accept 100 zero trajectories over Central V2, ODOM decodes, power stays OFF.

    PYTHONPATH=tools/linux python3 tools/linux/central_v2_dry_check.py <dir> [--odom-counts]

Copied from the Central V2 bring-up (Codex, tmp/central-v2-dfu/rc-dry.py)."""
import argparse
import json
from pathlib import Path
import time
from canable_rc import Link,next_boot

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('root', type=Path)
parser.add_argument('--odom-counts', action='store_true', help='Verify J4/J5/J6 counts are also relayed')
parser.add_argument('--drive-tag', help='Verify the expected drive build tag on each of the three units')
args = parser.parse_args()
if args.drive_tag is not None and (len(args.drive_tag) != 8 or any(
        digit not in '0123456789abcdefABCDEF' for digit in args.drive_tag)):
    parser.error('--drive-tag must be eight hexadecimal digits')
port,=Path('/dev/serial/by-id').glob('*Central_V2*')
root=args.root
with (root/'dry.jsonl').open('w',buffering=1) as log:
    link=Link(str(port),[1,2,3],args.drive_tag or '4b498a81',log,central_v2=True,odom_counts=args.odom_counts)
    if args.odom_counts:
        link.bus.on_record = lambda record: log.write(json.dumps(dict(odom_rec=record)) + '\n')
    try:
        end=time.monotonic()+3
        while time.monotonic()<end:
            link.poll(.008)
            if len(link.states)==len(link.hello)==3 and link.bus.safe(time.monotonic()):
                break
        else: raise RuntimeError("initial states incomplete")
        if args.drive_tag is not None:
            expected = int(args.drive_tag, 16)
            for unit, (boot, tag, version, caps) in sorted(link.hello.items()):
                if (boot, tag, version, caps) != (link.boots[unit], expected, 2, 1):
                    raise RuntimeError(f'ID{unit} HELLO build {tag:08x}, expected {expected:08x}, '
                                       f'protocol={version}, caps={caps}, boot={boot}')
        assert all(v[11]&0x24==0x24 and not v[11]&1 and not v[13] for _,v in link.states.values())
        assert link.bus.status["motor_en"]==0
        relay_before = {key: link.bus.status[key] for key in ('dropped', 'overrun_events')}
        host=next_boot()
        link.prepare(host,1)
        goals=[[link.states[i][1][6]/1000,0,0,0] for i in (1,2,3)]
        for seq in range(1,101):
            start=time.monotonic()
            link.cycle(host,1,seq,goals)
            while time.monotonic()-start<.01:
                link.poll(.001)
            assert link.bus.status["motor_en"]==0
            assert not any(v[11]&1 for _,v in link.states.values())
        link.wait(lambda:all(v[4]==100 for _,v in link.states.values()),seconds=.12)
        decoder = link.bus.decoder
        summary = decoder.summary()
        relay_after = {key: link.bus.status[key] for key in relay_before}
        print("ODOM diagnostics", {key: summary[key] for key in ('samples', 'sequence_gaps', 'errors')},
              "relay before", relay_before, "after", relay_after)
        if args.odom_counts:
            if (decoder.samples[0x304] < 2 or decoder.samples[0x344] < 2 or
                    decoder.last[0x304][0] != decoder.last[0x344][0]):
                raise RuntimeError('Expected continuous pose and encoder counts from the same F405 generation')
        print("Applied",{i:v[4] for i,(_,v) in link.states.items()},
              "pose",link.bus.decoder.summary()["samples"],
              "decode_errors",link.bus.decoder.summary()["errors"],
              "power",link.bus.status["motor_en"])
    finally:
        try: link.stop()
        finally: link.bus.shutdown()
