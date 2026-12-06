"""Offline clock-offset fit from measured wall headings and a 100 Hz F405 stream."""
import argparse
import json
from pathlib import Path

import numpy as np

from directional_replay import wall_heading, wall_index


def fit_clock(stamps, headings, odom_t, odom_yaw):
    # Search a small residual after coarse synchronization. Include a free yaw zero
    # and linear yaw drift, which otherwise look like a time shift on a single arc.
    grid = np.arange(-20, 20.01, .1)
    keep = (stamps >= odom_t[0]+.020) & (stamps <= odom_t[-1]-.020)
    stamps, headings = stamps[keep], headings[keep]
    if len(stamps) < 12:
        raise ValueError('Insufficient wall headings for clock fit')
    design = np.column_stack((np.ones(len(stamps)), stamps-stamps.mean()))
    yaw = np.unwrap(odom_yaw)
    predictions = np.stack([np.interp(stamps-shift/1000, odom_t, yaw) for shift in grid], axis=1)
    residuals = np.unwrap(headings)[:, None]-predictions
    residuals -= design @ np.linalg.lstsq(design, residuals, rcond=None)[0]
    sensitivity = (residuals[:, -1]-residuals[:, 0])/.04
    if np.sqrt(np.mean(sensitivity**2)) < .05:
        raise ValueError('Insufficient angular-rate variation to distinguish a clock shift')
    rms = np.sqrt(np.mean(residuals**2, axis=0))
    i = np.argmin(rms)
    if i in (0, len(grid)-1):
        raise ValueError('Clock fit reached the search boundary')
    return dict(offset_ms=round(float(grid[i]), 1), yaw_rmse_deg=float(np.rad2deg(rms[i])),
                scans=len(stamps))


def estimate(scans, log, label_offset_ms, gyro_log=None):
    tree = wall_index(scans)
    stamps, headings = [], []
    for t, ranges, odom, enabled in zip(scans['t'], scans['ranges'], scans['odom'], scans['enabled'], strict=True):
        if enabled:
            heading = wall_heading(tree, ranges, odom+scans['seed'], scans['laser'], fallback=False)
            if heading is not None:
                stamps.append(t+label_offset_ms/1000)
                headings.append(heading)
    t, h = np.asarray(stamps), np.asarray(headings)
    yaw = np.asarray(log['f405'])[::round(.01/log['dt']), 2]
    odom_t = np.arange(len(yaw))*.01
    if gyro_log is not None:
        if not np.isclose(gyro_log['dt'], .001) or len(gyro_log['sensor_ticks'])+1 != len(log['f405']):
            raise ValueError('Expected matching 1 ms sensor capture')
        rates = np.r_[gyro_log['initial_rate_rad_s'], np.asarray(gyro_log['sensor_ticks'])[:, 3]][::20]
        odom_t = np.arange(len(rates))*.02
        yaw = np.r_[0., np.cumsum(.01*(rates[1:]+rates[:-1]))]
    result = fit_clock(t, h, odom_t, yaw)
    # Dropping contiguous time blocks exposes dependence on a particular turn.
    folds = []
    for block in np.array_split(np.arange(len(t)), 4):
        mask = np.ones(len(t), dtype=bool)
        mask[block] = False
        try:
            folds.append(fit_clock(t[mask], h[mask], odom_t, yaw)['offset_ms'])
        except ValueError:
            folds.append(None)
    return dict(**result, leave_block_out_ms=folds)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scans', type=Path)
    parser.add_argument('motion', type=Path)
    parser.add_argument('--label-offset-ms', type=float, default=0.,
                        help='Test fixture only: add known offset to scan timestamps before fitting')
    parser.add_argument('--gyro-log', type=Path, help='Compare with 50 Hz simulated gyro integrated from the same run')
    args = parser.parse_args()
    gyro = json.loads(args.gyro_log.read_text())['straight'] if args.gyro_log else None
    with np.load(args.scans) as scans:
        print(json.dumps(estimate(dict(scans), json.loads(args.motion.read_text()), args.label_offset_ms, gyro)))
