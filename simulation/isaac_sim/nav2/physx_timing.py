"""Render rolling synthetic room scans along a recorded flat-floor PhysX trajectory."""
import argparse
import json
from pathlib import Path

import numpy as np

from high_speed_timing import ANGLES, wall_scan, write_scans


def prepare(log, directory, distance_gain, room_width=4., start_y=2., noise_seed=834, clock_ms=0., range_max=6., launch_walls=None, stationary_seed=219):
    dt = log['dt']
    truth = np.asarray(log['truth'])
    odom = np.asarray(log['f405'])
    odom[:, :2] *= distance_gain
    times = np.arange(len(truth))*dt
    stride = round(.01/dt)
    if len(odom) != len(times) or not np.isclose(stride*dt,.01):
        raise ValueError("Expected coincident truth and F405 histories divisible into 10 ms samples")
    seed = np.array([1. if log['command'][0]>0 else 29., start_y, 0.])
    world = truth + seed
    if np.any(world[:,:2] < .35) or np.any(world[:,:2] > np.array([30.,room_width])-.35):
        raise ValueError("Trajectory leaves the synthetic room")
    def interp(t, ts, samples):
        return np.stack([np.interp(t,ts,col) for col in samples.T],axis=-1)

    ends = np.arange(1, int(np.floor((times[-1]+1e-8)*10))+1)/10
    shift = clock_ms / 1000
    if not np.isfinite(shift) or abs(shift) >= .05:
        raise ValueError("Clock offset must be finite and below 50 ms in magnitude")
    ends = ends[(ends + shift <= times[-1]+1e-8) & (ends - .0125 + shift >= 0)]
    segments = []
    if launch_walls is not None:
        if log['command'][0] <= 0 or room_width-start_y < 1.:
            raise ValueError("Launch-wall trial requires forward travel and 1 m of room to the left")
        x, y = seed[:2]
        segments = [(x-.35, y+.95, x+1.65, y+.95),
                    (x+1.65, y+.95, x+1.65, y+.55)][:launch_walls]
    write_scans(directory, ends, shift, noise_seed, 30., seed, lambda t: interp(t,times,world),
                lambda t: interp(t,times[::stride],odom[::stride]), dict(clock_ms=clock_ms), room_width, range_max, segments)
    if launch_walls is not None:
        rng = np.random.default_rng(stationary_seed)
        stack = []
        for _ in range(11):
            distance, valid = wall_scan(np.tile(seed, (len(ANGLES), 1)), rng.normal(0, .012, len(ANGLES)),
                                        30., room_width, range_max, segments)
            stack.append(np.where(valid, distance, np.inf))
        with np.load(directory/'deskew.npz') as data:
            np.savez_compressed(directory/'stationary.npz', ranges=stack,
                                **{k: data[k] for k in ('grid','origin','resolution','range_max','laser')})
    return dict(dt=dt, truth=log['truth'], f405=odom.tolist(), initial=seed.tolist())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', type=Path)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--distance-gain', type=float, default=1.)
    parser.add_argument('--room-width', type=float, default=4.)
    parser.add_argument('--start-y', type=float, default=2.)
    parser.add_argument('--noise-seed', type=int, default=834)
    parser.add_argument('--clock-ms', type=float, default=0.,
                        help='Pair scans with odometry this many milliseconds later than actual capture')
    parser.add_argument('--range-max', type=float, default=6.)
    parser.add_argument('--launch-walls', type=int, choices=(0,1,2),
                        help='Add fixed synthetic wall segments near launch and generate a stationary scan stack')
    parser.add_argument('--stationary-seed', type=int, default=219)
    args = parser.parse_args()
    if not np.isfinite(args.distance_gain) or args.distance_gain <= 0:
        parser.error('--distance-gain must be finite and positive')
    args.directory.mkdir(parents=True,exist_ok=True)
    log = prepare(json.loads(args.log.read_text())['straight'], args.directory, args.distance_gain, args.room_width, args.start_y, args.noise_seed, args.clock_ms, args.range_max,
                  args.launch_walls, args.stationary_seed)
    (args.directory/'motion.json').write_text(json.dumps(log))
