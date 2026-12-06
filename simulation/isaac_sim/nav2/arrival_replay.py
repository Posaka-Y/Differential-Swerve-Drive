"""Replay relative CAN pose arrivals over a PhysX trajectory to isolate prediction age."""
import argparse
import json
from pathlib import Path

import numpy as np


def windows(records, duration, max_gap_s):
    poses = [r for r in records if r['id'] == '0x304']
    start = 0
    for end in range(1, len(poses)+1):
        if end < len(poses):
            last, curr = poses[end-1], poses[end]
            if (last['boot'] == curr['boot'] and curr['capture_us'] > last['capture_us']
                    and curr['host_s'] >= last['host_s']
                    and (curr['capture_us']-last['capture_us'])*1e-6 <= max_gap_s):
                if (curr['capture_us']-poses[start]['capture_us'])*1e-6 < duration:
                    continue
                yield poses[start:end]
        start = end


def evaluate(log, rows, base_delay_ms):
    # Map the fastest observed delivery in each short window to the assumed base delay.
    # A one-way log cannot identify the absolute delay or clock offset.
    capture = np.array([r['capture_us'] for r in rows], dtype=float)
    capture = (capture-capture[0])*1e-6
    received = np.array([r['host_s'] for r in rows])
    received -= received[0]
    arrival = received - np.min(received-capture) + base_delay_ms*.001
    odom = np.asarray(log['f405'])
    timeline = np.arange(len(odom))*log['dt']
    # Score only where arrivals are bracketed by recorded data and prediction is initialized.
    ticks = np.arange(0, min(timeline[-1], capture[-1]), .01)
    idx = np.searchsorted(arrival, ticks, side='right')-1
    valid = idx >= 1
    idx, ticks = idx[valid], ticks[valid]
    if not len(idx):
        return None
    xy = np.column_stack([np.interp(capture, timeline, coord) for coord in odom[:, :2].T])
    age = ticks-capture[idx]
    velocity = (xy[idx]-xy[idx-1])/(capture[idx]-capture[idx-1])[:, None]
    estimated = xy[idx]+age[:, None]*velocity
    reference = np.column_stack([np.interp(ticks, timeline, coord) for coord in odom[:, :2].T])
    error = 1000*np.linalg.norm(estimated-reference, axis=1)
    return dict(samples=len(rows), ticks=len(ticks), peak_age_ms=1000*age.max(),
                peak_prediction_mm=error.max(), over_20mm_ticks=int(np.sum(error > 20)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('motion', type=Path)
    parser.add_argument('can_jsonl', type=Path)
    parser.add_argument('--base-delay-ms', type=float, default=0.)
    parser.add_argument('--max-capture-gap-ms', type=float, default=float('inf'),
                        help='Split recordings at capture gaps larger than this threshold')
    args = parser.parse_args()
    if not args.max_capture_gap_ms > 0:
        parser.error('Capture gap limit must be positive')
    if not np.isfinite(args.base_delay_ms) or args.base_delay_ms < 0:
        parser.error('Base delay must be finite and nonnegative')
    log = json.loads(args.motion.read_text())
    with args.can_jsonl.open() as stream:
        records = map(json.loads, stream)
        reports = [evaluate(log, window, args.base_delay_ms)
                   for window in windows(records, (len(log['f405'])-1)*log['dt'],
                                         args.max_capture_gap_ms*.001)]
    reports = [r for r in reports if r]
    if not reports:
        parser.error('No complete timing windows with two available poses')
    print(json.dumps(dict(windows=len(reports), exceeding=sum(r['over_20mm_ticks'] > 0 for r in reports),
                          worst=max(reports, key=lambda r: r['peak_prediction_mm']),
                          median_peak_mm=float(np.median([r['peak_prediction_mm'] for r in reports])))))
