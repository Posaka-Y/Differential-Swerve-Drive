"""Estimate differential J5/J6 distance scale from moving windows and sampled gyro."""
import argparse
import json
from pathlib import Path

import numpy as np


def fit(log):
    dt = log['dt']
    if dt != .001:
        raise ValueError("Expected 1 ms encoder increments")
    samples = np.asarray(log['sensor_ticks'])
    # Use 50 Hz gyro endpoints, matching the current polling interval.
    gyro = np.r_[log['initial_rate_rad_s'],samples[19::20,3]]
    factors = []
    for start in range(0,len(gyro)-25,25):
        end = start+25
        ticks = samples[start*20:end*20]
        right, left = ticks[:,1:3].sum(axis=0)*np.array([-1.,1.])*(58*np.pi/8192)
        if abs(right+left) < 1000:
            continue
        yaw = .01*np.sum(gyro[start:end]+gyro[start+1:end+1])
        factors.append((160*yaw-(right-left))/(right+left))
    if len(factors) < 3:
        raise ValueError("Insufficient longitudinal motion for wheel scale comparison")
    return float(np.median(factors))


def apply(log, balance):
    counts = np.asarray(log['sensor_ticks'])
    total = counts[:,1:3].cumsum(axis=0)
    scaled = np.rint(total*np.array([1+balance,1-balance])).astype(np.int64)
    increments = np.diff(scaled,axis=0,prepend=np.zeros((1,2),dtype=np.int64))
    for row, (j5,j6) in zip(log['sensor_ticks'], increments, strict=True):
        row[1:3] = [int(j5),int(j6)]
    if 'f405' in log:
        log['original_f405'] = log.pop('f405')
    log['wheel_balance'] = balance


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('calibration',type=Path)
    parser.add_argument('target',type=Path)
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    balance = fit(json.loads(args.calibration.read_text())['straight'])
    data = json.loads(args.target.read_text())
    apply(data['straight'],balance)
    args.output.write_text(json.dumps(data,allow_nan=False))
    print(balance)
