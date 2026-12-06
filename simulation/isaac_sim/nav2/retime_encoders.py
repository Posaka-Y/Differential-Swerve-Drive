"""Retime a measured trajectory and its raw sensor signals for speed-envelope SIL."""
import argparse
import json
from pathlib import Path

import numpy as np


def retime(log, target_mps):
    dt = log['dt']
    truth = np.array(log['truth'], dtype=float)
    samples = np.asarray(log['sensor_ticks'])
    if dt != .001 or len(samples)+1 != len(truth) or not 0 < target_mps <= 4.273:
        raise ValueError('Expected 1 ms speed trial and a target in (0, 4.273] m/s')
    peak = np.linalg.norm(np.diff(truth[::10, :2], axis=0), axis=1).max()/.01
    if peak <= 0:
        raise ValueError('Cannot retime a stationary trace')
    ratio = target_mps/peak
    old_ticks = np.arange(len(truth))
    source = np.minimum(np.arange(int(np.ceil(old_ticks[-1]/ratio))+1)*ratio, old_ticks[-1])
    def sample(values):
        return np.column_stack([np.interp(source, old_ticks, col) for col in values.T])
    truth[:, 2] = np.unwrap(truth[:, 2])
    truth = sample(truth)
    # Rounding cumulative counts preserves the signed encoder total at the endpoint.
    totals = np.vstack((np.zeros(3), samples[:, :3].cumsum(axis=0)))
    counts = np.diff(np.rint(sample(totals)).astype(int), axis=0)
    gyro = np.interp(source, old_ticks, np.r_[log['initial_rate_rad_s'], samples[:, 3]])*ratio
    actual = np.linalg.norm(np.diff(truth[::10, :2], axis=0), axis=1).max()/.01
    ticks = [[int(a), int(b), int(c), g] for (a, b, c), g in zip(counts, gyro[1:], strict=True)]
    return dict(dt=dt, command=log['command'], sensor_ticks=ticks, initial_rate_rad_s=gyro[0],
                truth=truth.tolist(), time_scale=ratio, source_peak_mps=peak, retimed_peak_mps=actual)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--target-mps', type=float, required=True)
    args = parser.parse_args()
    log = retime(json.loads(args.source.read_text())['straight'], args.target_mps)
    args.output.write_text(json.dumps(dict(straight=log), allow_nan=False))
