#!/usr/bin/env python3
"""Record every decoded F405 ODOM record from the Central V2 USB monitor to JSONL.

Receive-only: sends nothing but the monitor's `odom-bin` / `stop` stream
commands, never drive or permission frames. Use it when the drive link is a
separate adapter; when the RC runner itself runs with --odom-feedback, its log
already contains the same `odom_rec` lines.

    python3 tools/linux/odom_capture.py --output .local/odom-tests/<date>/1m-r01.jsonl
"""
import argparse
import json
import signal
import sys
import time
from pathlib import Path

from odom_feedback import OdomFeed


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--port', help='default: /dev/serial/by-id/*Central_V2*')
    p.add_argument('--output', required=True, help='JSONL, never overwritten')
    p.add_argument('--seconds', type=float, default=0, help='0 = until Ctrl-C')
    a = p.parse_args(argv)
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    if a.port is None:
        ports = list(Path('/dev/serial/by-id').glob('*Central_V2*'))
        if len(ports) != 1:
            p.error('expected exactly one Central V2 USB port, or pass --port')
        a.port = str(ports[0])
    feed = OdomFeed(a.port)
    counts = {}
    with out.open('x') as f:
        def record(r):
            counts[r['id']] = counts.get(r['id'], 0) + 1
            f.write(json.dumps(dict(odom_rec=r)) + '\n')
        feed.on_record = record
        f.write(json.dumps(dict(event='capture_start', port=a.port, wall=time.time())) + '\n')
        feed.start()
        started = time.monotonic()
        try:
            while not a.seconds or time.monotonic() - started < a.seconds:
                time.sleep(1.0)
                last = feed.decoder.latest
                pose = last.get(0x304)
                raw = last.get(0x344)
                status = feed.status or {}
                led = {key: status[key] for key in ('led_fresh', 'led_display') if key in status}
                print(json.dumps(dict(t=round(time.monotonic() - started, 1), frames=counts,
                                      errors=dict(feed.decoder.errors), error=feed.error, **led,
                                      pose=None if pose is None else {k: pose[k] for k in ('x_mm', 'y_mm', 'yaw_deg', 'validity')},
                                      counts=None if raw is None else raw['counts'])), flush=True)
                if feed.error:
                    break
        except KeyboardInterrupt:
            pass
        finally:
            feed.stop()
            f.write(json.dumps(dict(event='capture_stop', wall=time.time(), frames=counts,
                                    errors=dict(feed.decoder.errors), gaps={hex(k): v for k, v in feed.decoder.gaps.items()},
                                    ident=feed.decoder.ident, error=feed.error)) + '\n')
    return 1 if feed.error else 0


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    sys.exit(main())
