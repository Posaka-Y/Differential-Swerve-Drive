#!/usr/bin/env python3
"""Excitation-off check: 3 units accept 100 zero trajectories over Central V2, ODOM decodes, power stays OFF.

    PYTHONPATH=tools/linux python3 tools/linux/central_v2_dry_check.py <dir>   (writes <dir>/dry.jsonl)

Copied from the Central V2 bring-up (Codex, tmp/central-v2-dfu/rc-dry.py)."""
from pathlib import Path
import sys,time
from canable_rc import Link,next_boot

port,=Path('/dev/serial/by-id').glob('*Central_V2*')
root=Path(sys.argv[1])
with (root/'dry.jsonl').open('w',buffering=1) as log:
    link=Link(str(port),[1,2,3],"4b498a81",log,central_v2=True)
    try:
        end=time.monotonic()+3
        while time.monotonic()<end:
            link.poll(.008)
            if len(link.states)==len(link.hello)==3 and link.bus.safe(time.monotonic()):
                break
        else: raise RuntimeError("initial states incomplete")
        assert all(v[11]&0x24==0x24 and not v[11]&1 and not v[13] for _,v in link.states.values())
        assert link.bus.status["motor_en"]==0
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
        print("Applied",{i:v[4] for i,(_,v) in link.states.items()},
              "pose",link.bus.decoder.summary()["samples"],
              "decode_errors",link.bus.decoder.summary()["errors"],
              "power",link.bus.status["motor_en"])
    finally:
        try: link.stop()
        finally: link.bus.shutdown()
