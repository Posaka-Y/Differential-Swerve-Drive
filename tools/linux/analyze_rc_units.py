#!/usr/bin/env python3
"""Offline CANable RC unit comparison; never opens hardware.

A coupled ground run compares units in their mounting positions, not isolated
unit characteristics. Raw C620 current is not a wheel torque measurement.
"""
import argparse
import bisect
import json
import math
from pathlib import Path
import statistics
import struct
import logio

STATE = struct.Struct('<QQQIIIiiiiiHHI')
TRAJECTORY = struct.Struct('<QQIIiiiiiI')


def describe(values):
    if not values:
        return None
    ordered = sorted(values)
    return dict(n=len(values), mean=statistics.mean(values),
                p95=ordered[math.ceil(.95 * len(ordered)) - 1],
                max=max(values))


def compare(rows, signs, current_limit=4000, integral_limit=1200):
    targets = {u: {} for u in signs}
    states = {u: [] for u in signs}
    diagnostics = {u: [] for u in signs}
    commits = []
    for row in rows:
        at = row.get('t')
        if not isinstance(at, (int, float)) or not math.isfinite(at):
            continue
        if 'data' not in row:
            continue
        data = bytes.fromhex(row['data'])
        ident = int(row.get('tx_id', row.get('id', '-1')), 16)
        if 'tx_id' in row:
            if ident == 0x21 and len(data) == 24:
                commits.append(at)
            u = ident - 0x230
            if u in signs and len(data) == 48:
                v = TRAJECTORY.unpack(data)
                targets[u][v[:3]] = (at, v)
        else:
            u = ident - 0x2b0
            if u in signs and len(data) == 64:
                states[u].append((at, STATE.unpack(data)))
            u = ident - 0x2d0
            if u in signs and len(data) == 64:
                diagnostics[u].append((at, data))
    result = dict(commit_gaps_ms=describe([(b-a)*1000 for a,b in zip(commits, commits[1:])]),
                  units={})
    for u, sign in signs.items():
        valid = []
        stable_since = None
        stable_rpm = None
        previous = None
        for at, v in sorted(states[u]):
            target = targets[u].get((v[0], v[1], v[4]))
            good = bool(v[11] & 1) and v[12] & 7 == 7 and v[13] == 0 and target is not None
            if not good:
                previous = None
                stable_since = None
                continue
            sent, q = target
            if at < sent or at-sent > .15:
                previous = None
                stable_since = None
                continue
            rpm = q[7]/1000 * sign
            angle_error = abs(q[4]-v[6])/1000
            quiet = abs(rpm) >= 30 and abs(q[5]) <= 1000 and abs(q[6]) <= 1000 and abs(q[8]) <= 1000 and angle_error <= 5
            # A stationary command must persist for 0.5s before being called
            # steady. Reset on gaps, sessions, reversals or target changes.
            if not quiet:
                stable_since = None
            elif previous is None or at-previous[0] > .05 or q[:2] != previous[1][:2] or stable_rpm is None or abs(rpm-stable_rpm) > 2:
                stable_since = at
                stable_rpm = rpm
            elif stable_since is None:
                stable_since = at
                stable_rpm = rpm
            previous = (at, q, rpm)
            valid.append(dict(t=at, state=v, target=rpm, actual=v[8]/1000*sign,
                              angle_error=angle_error,
                              steady=quiet and stable_since is not None and at-stable_since >= .5))
        times = [v['t'] for v in valid]
        for at, d in diagnostics[u]:
            j = bisect.bisect_right(times, at)-1
            if j < 0 or at-times[j] > .04:
                continue
            sample = valid[j]
            v = sample['state']
            if struct.unpack_from('<Q', d, 16)[0] != v[2]:
                continue
            # Compare MCU timestamps as unsigned wrapping microseconds. Host
            # receipt proximity alone can pair queued samples incorrectly.
            stamp = struct.unpack_from('<I', d, 28)[0]
            delta = (stamp-v[5]+2**31) % 2**32 - 2**31
            if abs(delta) > 30000:
                continue
            flags = struct.unpack_from('<I', d, 60)[0]
            if flags & 15 != 15:
                continue
            steer, drive, m1, m2 = struct.unpack_from('<hhhh', d, 32)
            if m1 == -32768 or m2 == -32768:
                continue
            sample['current'] = dict(command_peak=max(abs(steer+drive), abs(steer-drive)),
                                     feedback_peak=max(abs(m1), abs(m2)))
            if flags & 32:
                sample['current']['integral'] = abs(struct.unpack_from('<h', d, 42)[0])
        def summary(samples):
            currents = [s['current'] for s in samples if 'current' in s]
            integrals = [c['integral'] for c in currents if 'integral' in c]
            return dict(samples=len(samples),
                        abs_speed_error_rpm=describe([abs(s['target']-s['actual']) for s in samples]),
                        abs_steer_error_deg=describe([s['angle_error'] for s in samples]),
                        target_abs_rpm=describe([abs(s['target']) for s in samples]),
                        actual_abs_rpm=describe([abs(s['actual']) for s in samples]),
                        current_samples=len(currents),
                        motor_command_peak_raw=describe([c['command_peak'] for c in currents]),
                        motor_feedback_peak_raw=describe([c['feedback_peak'] for c in currents]),
                        motor_command_limit_fraction=(sum(c['command_peak'] >= current_limit-2 for c in currents)/len(currents) if currents else None),
                        drive_integral_limit_fraction=(sum(i >= integral_limit-1 for i in integrals)/len(integrals) if integrals else None))
        result['units'][u] = dict(active=summary(valid),
                                  steady_forward=summary([s for s in valid if s['steady'] and s['target'] > 0]),
                                  steady_reverse=summary([s for s in valid if s['steady'] and s['target'] < 0]),
                                  diag_frames=len(diagnostics[u]))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    parser.add_argument('--condition', required=True, choices=['airborne', 'ground-coupled', 'isolated-load', 'unknown'])
    parser.add_argument('--alignment', type=Path, required=True)
    parser.add_argument('--current-limit-raw', type=int, default=4000)
    parser.add_argument('--integral-limit-raw', type=int, default=1200)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    from canable_rc import front_posture
    _, wheel_signs = front_posture(json.loads(args.alignment.read_text()))
    with logio.open_text(args.log) as source:
        result = compare((json.loads(line) for line in source), dict(enumerate(wheel_signs, 1)), args.current_limit_raw, args.integral_limit_raw)
    result.update(condition=args.condition, source=str(args.log),
                  assumed_limits_raw=dict(motor=args.current_limit_raw, integral=args.integral_limit_raw),
                  interpretation='Observed performance only; coupled ground data does not isolate unit variation. Motor current is not measured wheel torque. Missing current statistics are unknown, not zero. Steady means >=0.5s stable target, >=30rpm, steer error <=5deg; not a guaranteed settled response.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x') as output:
        json.dump(result, output, indent=2)
        output.write('\n')
    for unit, metrics in result['units'].items():
        print(json.dumps(dict(unit=unit, **metrics)))


if __name__ == '__main__':
    main()
