#!/usr/bin/env python3
"""Estimate course deflection from a fixed side-beam sector, without a wall line fit."""
import argparse
import json
import math
from pathlib import Path

import numpy as np

from analyze_wall_patch import windows
from lidar_wall_capture import decode_ranges


def sector_gap_mm(ranges, angles, beam_deg, half_width_deg, expected_m, gate_m):
    delta = np.remainder(angles - math.radians(beam_deg) + math.pi, 2 * math.pi) - math.pi
    selected = np.abs(delta) <= math.radians(half_width_deg)
    projected = ranges[selected] * np.cos(delta[selected])
    good = projected[np.isfinite(projected) & (np.abs(projected - expected_m) <= gate_m)]
    if len(good) < 5 or len(good) * 2 < int(selected.sum()):
        return None
    return float(np.median(good) * 1000)


def analyze(drive, lidar, beam, width, expected, gate):
    still = windows(drive)
    grouped = {name: dict(gaps=[], line_fit=[], total=0) for name in still}
    motion_start = still['start'][1] + .2
    motion_end = still[list(still)[-1]][1] + .2
    motion_gaps = []
    motion_scans = 0
    with lidar.open() as stream:
        meta = json.loads(next(stream))
        if meta.get('clock') != 'viewer receipt monotonic':
            raise ValueError('expected shared host receipt timestamp')
        angles = meta['angle_min'] + meta['angle_increment'] * np.arange(meta['n_ranges'])
        for line in stream:
            scan = json.loads(line)
            t = scan['t']
            names = [name for name, (a, b, _) in still.items() if a <= t <= b]
            during = motion_start <= t <= motion_end
            if not (names or during):
                continue
            gap = sector_gap_mm(decode_ranges(scan['ranges_mm']), angles, beam, width, expected, gate)
            if during:
                motion_scans += 1
                if gap is not None:
                    motion_gaps.append(gap)
            for name in names:
                observation = grouped[name]
                observation['total'] += 1
                if gap is not None:
                    observation['gaps'].append(gap)
                fitted = scan.get('guard', {}).get('wall0_d_m')
                if fitted is not None:
                    observation['line_fit'].append(fitted * 1000)
    stops = {}
    for name, data in grouped.items():
        gaps, fitted, total = data['gaps'], data['line_fit'], data['total']
        stops[name] = dict(matched=len(gaps), total=total,
                           gap_mm=float(np.median(gaps)) if len(gaps) >= max(10, .8 * total) else None,
                           gap_scatter_mm=float(np.std(gaps)) if gaps else None,
                           line_fit_mm=float(np.median(fitted)) if fitted else None)
    legs = []
    start_yaw = still['start'][2][2]
    axis = np.array([math.cos(start_yaw), math.sin(start_yaw)])
    names = list(still)
    for first, last in zip(names, names[1:]):
        a, b = stops[first], stops[last]
        dx = abs(float((still[last][2][:2] - still[first][2][:2]) @ axis)) * 1000
        row = dict(start=first, end=last, odom_along_mm=dx)
        if a['gap_mm'] is not None and b['gap_mm'] is not None and dx > 0:
            delta = b['gap_mm'] - a['gap_mm']
            row.update(distance_change_mm=delta, path_angle_deg=math.degrees(math.atan2(delta, dx)))
        legs.append(row)
    motion = dict(matched=len(motion_gaps), total=motion_scans)
    initial_gap = stops['start']['gap_mm']
    if initial_gap is not None and motion_gaps:
        motion.update(min_change_mm=min(motion_gaps) - initial_gap,
                      max_change_mm=max(motion_gaps) - initial_gap)
    return dict(beam_deg=beam, half_width_deg=width, expected_gap_m=expected,
                same_surface_gate_m=gate, stops=stops, legs=legs, during=motion)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('drive', type=Path)
    p.add_argument('lidar', type=Path)
    p.add_argument('--beam-deg', type=float, default=-90.)
    p.add_argument('--half-width-deg', type=float, default=3.)
    p.add_argument('--expected-gap-m', type=float, required=True)
    p.add_argument('--gate-m', type=float, default=.12)
    a = p.parse_args()
    if not all(map(math.isfinite, (a.beam_deg, a.half_width_deg, a.expected_gap_m, a.gate_m))) or not (
            0 < a.half_width_deg <= 15 and 0 < a.gate_m < a.expected_gap_m):
        p.error('expected finite beam geometry and a positive wall range')
    print(json.dumps(analyze(a.drive, a.lidar, a.beam_deg, a.half_width_deg,
                             a.expected_gap_m, a.gate_m), indent=2))


if __name__ == '__main__':
    main()
