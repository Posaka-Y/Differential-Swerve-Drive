#!/usr/bin/env python3
"""Compare wall-normal displacement and ODOM on the shared host receipt clock."""

import argparse
import json
import math
from pathlib import Path

import numpy as np

from lidar_wall_capture import decode_ranges
from lidar_walls import WallTracker, points


def fit_shift(times, projection, scan_times, measured):
    """Report lag and sensitivity. Separate scale/offset from the lag fit."""
    shifts = np.arange(-40, 41) * .005

    def rmse(shift):
        p = np.interp(scan_times + shift, times, projection)
        design = np.column_stack((p, np.ones(len(p))))
        coeff, *_ = np.linalg.lstsq(design, measured, rcond=None)
        return float(np.sqrt(np.mean(np.square(design @ coeff - measured))))

    errors = np.asarray([rmse(s) for s in shifts])
    best = int(np.argmin(errors))
    interval = shifts[errors <= errors[best] + .15]
    return dict(shift_ms=round(float(shifts[best]) * 1000),
                rmse_mm=round(float(errors[best]), 3), zero_shift_rmse_mm=round(rmse(0), 3),
                near_min_ms=[round(float(interval[0]) * 1000), round(float(interval[-1]) * 1000)],
                search_limit_hit=best in (0, len(shifts) - 1))


def measure(drive, lidar, seed_normal_deg, seed_distance_m):
    if not math.isfinite(seed_normal_deg) or not math.isfinite(seed_distance_m) or not 0 < seed_distance_m <= 12:
        raise ValueError('expected a finite front wall seed within 12 m')
    events, poses = [], []
    for line in drive.open():
        row = json.loads(line)
        if 'event' in row:
            events.append(row)
        r = row.get('odom_rec', {})
        if r.get('id') == '0x304' and r['value']['validity'] & 7 == 7:
            poses.append((r['received_monotonic_s'], r['value']))
    if len(poses) < 2:
        raise ValueError('need ODOM with shared host receipt timestamps')
    # Multiple assembled records can arrive in one USB read. Use the last
    # sample at that receipt time rather than implicitly interpolating ties.
    poses = sorted(dict(poses).items())
    windows = []
    active = None
    for e in events:
        if e.get('event') == 'auto_phase' and e.get('phase') in ('out', 'back'):
            active = e
        elif active and e.get('event') == 'auto_leg_end' and e.get('leg') == active['phase']:
            windows.append((active['trial'], active['phase'], active['t'] - .8, e['t'] + 1.))
            active = None
    if not windows:
        raise ValueError('no completed straight legs')

    tracker = WallTracker(gate_deg=3, gate_m=.08)
    tracker.tracks.append(dict(name='front', normal_deg=seed_normal_deg, d_m=seed_distance_m))
    scans, fitted = [], []
    with lidar.open() as stream:
        meta = json.loads(next(stream))
        if meta.get('clock') != 'viewer receipt monotonic':
            raise ValueError('need the LiDAR viewer host receipt clock')
        for line in stream:
            row = json.loads(line)
            t = row['t']
            if t < windows[0][2] - 1 or t > windows[-1][3]:
                continue
            scans.append(t)
            p, a = points(meta['angle_min'], meta['angle_increment'], decode_ranges(row['ranges_mm']), 12)
            fit = tracker.refit(p[np.abs(a) <= math.radians(35)], band_m=.04,
                                min_points=15, max_rms_m=.022)['front']
            if fit is not None:
                fitted.append((t, -1000 * fit['d_m'], fit['normal_deg']))

    times = np.asarray([t for t, _ in poses])
    coordinates = np.asarray([[v['x_mm'], v['y_mm']] for _, v in poses])
    yaw = np.unwrap(np.radians([v['yaw_deg'] for _, v in poses]))
    fit = np.asarray(fitted).reshape(-1, 3)
    scan_t = np.asarray(scans)
    legs = []
    for trial, leg, lo, hi in windows:
        use = (fit[:, 0] >= max(lo, times[0]+.2)) & (fit[:, 0] <= min(hi, times[-1]-.2))
        t, d, angles = fit[use].T
        total = int(((scan_t >= lo) & (scan_t <= hi)).sum())
        result = dict(trial=trial, leg=leg, matched=len(t), total=total)
        if len(t) >= 30 and np.ptp(d) >= 40:
            # Convert measured distance to an ODOM-frame projection along
            # the fixed wall normal. The rotor/laser lever arm is uncalibrated.
            heading = float(np.median(np.radians(angles) + np.interp(t, times, yaw)))
            projection = coordinates @ [math.cos(heading), math.sin(heading)]
            result.update(fit_shift(times, projection, t, d))
        legs.append(result)
    return dict(seed_normal_deg=seed_normal_deg, seed_distance_m=seed_distance_m, legs=legs)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('drive', type=Path)
    p.add_argument('lidar', type=Path)
    p.add_argument('--normal-deg', required=True, type=float)
    p.add_argument('--distance-m', required=True, type=float)
    args = p.parse_args()
    print(json.dumps(measure(args.drive, args.lidar, args.normal_deg, args.distance_m), indent=2))


if __name__ == '__main__':
    main()
