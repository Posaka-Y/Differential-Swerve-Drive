"""Audit Central's held pose against received wheel samples in a fullrate capture."""
import argparse
from bisect import bisect_right
from collections import Counter
import json
from math import cos, sin
from pathlib import Path

from tools.constants.robot_constants import ODOMETRY
from tools.current_size import records
from tools.fullrate.usb_mcap import indexed
from tools.link import dsd_link as link


def audit(states, raw):
    """Single-boot capture. Compare consecutive RUN states in Central microseconds."""
    stamps = [r[0] for r in raw]
    for times in (stamps, [s[0] for s in states]):
        if len(times) < 2 or any(a >= b for a, b in zip(times, times[1:])):
            raise ValueError("missing or unordered Central timestamps")
    counts = Counter()
    events = []
    worst = 0.
    for a, b in zip(states, states[1:]):
        if a[7] != 3 or b[7] != 3:
            continue
        lo, hi = (bisect_right(stamps, s[0]) for s in (a, b))
        if not lo or a[10] or b[10]:
            raise ValueError("missing baseline or degraded fusion")
        counts[hi-lo] += 1
        # Mirror nominal CentralFusion::step. Start from the preceding published
        # pose so accumulated float rounding cannot obscure one interval.
        x, y, yaw = a[1:4]
        for i in range(lo, hi):
            dt = (stamps[i]-stamps[i-1])*1e-6
            j4, j5, j6 = raw[i][1:4]
            omega = raw[i][9]*ODOMETRY['imu_link']['rotation_to_base'][2][2]
            vx = .5*(j5+j6+(ODOMETRY['j5']['y_m']+ODOMETRY['j6']['y_m'])*omega)
            vy = j4-ODOMETRY['j4']['x_m']*omega
            mid = yaw+.5*omega*dt
            x += (cos(mid)*vx-sin(mid)*vy)*dt
            y += (sin(mid)*vx+cos(mid)*vy)*dt
            yaw += omega*dt
        error = abs(complex(x-b[1], y-b[2]))*1000
        worst = max(worst, error)
        if hi-lo != 1:
            events.append(dict(central_us=b[0], state_dt_us=b[0]-a[0],
                               raw_us=stamps[lo:hi], age_us=[a[0]-stamps[lo-1], b[0]-stamps[hi-1]],
                               step_mm=abs(complex(b[1]-a[1], b[2]-a[2]))*1000,
                               replay_error_mm=error))
    if not counts:
        raise ValueError("no consecutive RUN states")
    return dict(samples_per_interval=dict(counts), max_replay_error_mm=worst, events=events)


def analyze(folder):
    meta = json.loads((folder/'fullrate_capture.json').read_text())
    if meta['error'] or meta['dropped_batches'] or not meta['binding']:
        raise ValueError("incomplete capture")
    decoder = link.Decoder()
    rows = {link.STATE_FAST: [], link.IMU_ODOM_RAW: []}
    for _, data in indexed(folder):
        for packet in decoder.feed(data):
            for kind, payload in records(packet):
                if kind in rows:
                    rows[kind].append(link.LAYOUT[kind].unpack(payload))
    if decoder.drops:
        raise ValueError("USB decode drops")
    return audit(rows[link.STATE_FAST], rows[link.IMU_ODOM_RAW])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    print(json.dumps(analyze(parser.parse_args().folder), indent=2))
