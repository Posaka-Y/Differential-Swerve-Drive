"""Bound F405 pose delivery age using earlier receipts on the same host clock."""
import argparse
from collections import deque
import json
import math
from pathlib import Path


def usb_pose_records(records):
    """Yield the first fresh USB observation of each accepted F405 pose."""
    previous = None
    for record in records:
        pose = record.get('rx', {})
        if pose.get('type') != 'odom_state' or not pose.get('fresh'):
            continue
        capture = pose.get('capture_us')
        if not isinstance(capture, str) or len(capture) != 16:
            raise ValueError('Need F405 capture_us from central USB monitor dev.5 or later')
        key = (pose['boot'], pose['frame_epoch'], pose['config_revision'], pose['sequence'])
        if key == previous:
            continue
        previous = key
        yield dict(id='0x304', boot=key[0], frame_epoch=key[1], config_revision=key[2],
                   capture_us=int(capture, 16), host_s=record['host_s'])


def summarize(records, rate_bound_ppm=1000., window_s=1.):
    if not (math.isfinite(rate_bound_ppm) and 0 <= rate_bound_ppm < 1e6
            and math.isfinite(window_s) and window_s > 0):
        raise ValueError("Expected finite clock rate tolerance and positive window")
    # For two captures in acquisition order, the maximum possible elapsed host
    # time is delta_capture * scale. Any extra receipt interval is an increase
    # in delivery delay. The earlier sample's delivery delay was nonnegative.
    scale = 1. + rate_bound_ppm*1e-6
    minimum = deque()
    previous = None
    samples = bounded = over_50 = over_100 = 0
    largest = None
    for row in records:
        if row['id'] != '0x304':
            continue
        samples += 1
        generation = (row['boot'],row['frame_epoch'],row['config_revision'])
        tick, host = row['capture_us'], row['host_s']
        if not math.isfinite(host):
            raise ValueError("Expected finite host receipt time")
        if (previous is None or generation != previous[0] or tick <= previous[1]
                or host < previous[2]):
            minimum.clear()
            start_tick, start_host = tick, host
        previous = generation, tick, host
        while minimum and tick-minimum[0][0] > window_s*1e6:
            minimum.popleft()
        residual = (host-start_host)-(tick-start_tick)*1e-6*scale
        if minimum:
            bounded += 1
            bound = max(0., residual-minimum[0][1])*1000
            over_50 += bound > 50
            over_100 += bound > 100
            if largest is None or bound > largest['lower_bound_ms']:
                largest = dict(lower_bound_ms=bound, host_s=host, capture_us=tick,
                               earlier_capture_us=minimum[0][0], generation=generation)
        while minimum and minimum[-1][1] >= residual:
            minimum.pop()
        minimum.append((tick,residual))
    return dict(samples=samples, comparable=bounded, above_50ms=over_50,
                above_100ms=over_100, largest=largest)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('decoded',type=Path)
    parser.add_argument('--usb-monitor',action='store_true',help='Read timestamped Teensy monitor USB JSONL')
    parser.add_argument('--rate-bound-ppm',type=float,default=1000.)
    parser.add_argument('--window-s',type=float,default=1.)
    args=parser.parse_args()
    with args.decoded.open() as stream:
        records = map(json.loads, stream)
        if args.usb_monitor:
            records = usb_pose_records(records)
        print(json.dumps(summarize(records,args.rate_bound_ppm,args.window_s)))
