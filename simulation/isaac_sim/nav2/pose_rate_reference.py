"""Generate a truth-derived angular-rate input for offline sensor isolation in SIL."""
import argparse
import json
from pathlib import Path

import numpy as np


def replace_rate(motion, gain):
    truth = np.asarray(motion['truth'])
    ticks = motion['sensor_ticks']
    if (truth.shape != (len(ticks) + 1, 3) or not ticks or
            not np.isfinite(truth).all() or not np.isfinite(gain) or gain <= 0 or
            not np.isfinite(motion['dt']) or motion['dt'] <= 0):
        raise ValueError('Expected finite poses per tick plus the initial pose, positive gain and dt')
    rate = np.gradient(np.unwrap(truth[:, 2]), motion['dt']) * gain
    motion['initial_rate_rad_s'] = rate[0]
    for sample, value in zip(ticks, rate[1:], strict=True):
        sample[3] = value
    # A cached F405 result used the original sensor stream.
    motion.pop('f405', None)
    motion['gyro_reference'] = dict(source='simulated_pose_derivative', gain=gain)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--gain', type=float, default=1.)
    args = parser.parse_args()
    data = json.loads(args.input.read_text())
    replace_rate(data['straight'], args.gain)
    args.output.write_text(json.dumps(data, allow_nan=False))
