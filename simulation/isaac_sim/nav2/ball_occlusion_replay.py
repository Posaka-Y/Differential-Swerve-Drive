"""Compare foreground floor balls with clear-wall scans on one recorded speed trial."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

from high_speed_timing import ANGLES, write_scans
from directional_replay import constrain
from latency_replay import compare
from tools.localization.ball_candidates import detect_balls, without_ball_returns
from tools.localization.core import Scan

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from perception.field import BALL_DIAMETER_M


def run(source, destination, centers, scan_height, seed, gap_start=2.5, range_max=2., gap_duration=2.):
    log = json.loads(source.read_text())
    truth = np.asarray(log['truth'])+log['initial']
    odom = np.asarray(log['f405'])[::10]
    dt = log['dt']
    if not np.isclose(dt, .001) or not 0 < scan_height < BALL_DIAMETER_M:
        raise ValueError('Expected 1 ms speed trial and a beam height intersecting floor balls')
    radius = np.sqrt(scan_height*(BALL_DIAMETER_M-scan_height))
    circles = [(x, y, radius) for x, y in centers]
    ends = np.arange(1, int(np.floor((len(truth)-1)*dt*10+1e-9))+1)/10
    if not np.isfinite(gap_duration) or gap_duration < 0:
        raise ValueError('Expected a finite nonnegative scan outage duration')
    enabled = (ends < gap_start) | (ends >= gap_start+gap_duration)
    def interpolate(t, step, values):
        return np.stack([np.interp(t, np.arange(len(values))*step, col) for col in values.T], axis=-1)
    def filter_balls(ranges, end):
        scan = Scan(end-.0125, ANGLES[0], ANGLES[1]-ANGLES[0], .0125/(len(ANGLES)-1), .1, range_max, ranges)
        return np.isfinite(without_ball_returns(scan, detect_balls(scan, scan_height, BALL_DIAMETER_M)).ranges)
    scores = {}
    for mode in ('clear', 'balls', 'masked'):
        path = destination/mode
        path.mkdir(parents=True, exist_ok=True)
        write_scans(path, ends, 0., seed, 30., np.asarray(log['initial']),
                    lambda t: interpolate(t, dt, truth), lambda t: interpolate(t, .01, odom),
                    {}, 8., range_max, circles=circles if mode != 'clear' else (),
                    scan_filter=filter_balls if mode == 'masked' else None)
        with np.load(path/'deskew.npz') as f:
            data = dict(f, enabled=enabled)
        # This mode uses a known starting pose and never consumes an AMCL pose.
        pose = constrain(data, dict(t=ends.tolist(), amcl=data['odom']), align_heading=True,
                         track_walls=True, trusted_seed=True, align_start=True, heading_window_s=0)
        scores[mode] = compare(log, pose, enabled, 50, True)['capture']
        if mode == 'masked':
            joined = constrain(data, dict(t=ends.tolist(), amcl=data['odom']), align_heading=True,
                               track_walls=True, trusted_seed=True, align_start=True,
                               heading_window_s=0, join_fragments=True)
            scores['masked_joined'] = compare(log, joined, enabled, 50, True)['capture']
        with np.load(path/'raw.npz') as f:
            raw = f['ranges'][enabled]
        if mode == 'clear':
            clear = raw
        elif mode == 'balls':
            obscured = np.isfinite(clear) & (raw < clear)
            wall_count = np.isfinite(clear).sum(axis=1)
            scores['occlusion'] = dict(wall_beams=int(wall_count.sum()), blocked=int(obscured.sum()),
                max_fraction=float((obscured.sum(axis=1)/np.maximum(1, wall_count)).max()))
    return scores


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('motion', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--ball', nargs=2, type=float, action='append', required=True, metavar=('X_M','Y_M'))
    parser.add_argument('--scan-height', type=float, default=.0398)
    parser.add_argument('--noise-seed', type=int, default=834)
    parser.add_argument('--gap-start', type=float, default=2.5)
    parser.add_argument('--range-max', type=float, default=2., help='Effective scan range in metres (up to 6)')
    parser.add_argument('--gap-duration', type=float, default=2., help='Scan outage duration in seconds')
    args = parser.parse_args()
    print(json.dumps(run(args.motion, args.output, args.ball, args.scan_height, args.noise_seed, args.gap_start, args.range_max, args.gap_duration)))
