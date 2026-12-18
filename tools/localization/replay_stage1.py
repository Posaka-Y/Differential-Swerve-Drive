"""Replay amcl-corridor/{red,blue}.json with corresponding nominal Nav2 NPZ."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

import numpy as np

from .core import GridMatcher, Localizer, LossLimits, Odom, Pose, Scan


def replay(log, data, matcher, method, limits=LossLimits()):
    loc = Localizer(matcher, Pose(*data["laser"]), limits, filter=method)
    initial = Pose(*log["initial"])
    dt = log["dt"]
    scans = {round(t/dt): i for i, t in enumerate(data["t"])}
    errors, times = [], []
    first_alert = {}
    matches, states = Counter(), Counter()
    for tick in range(0, max(scans)+1, round(.01/dt)):
        t = tick*dt
        sample = Odom(t, (1, 0, 5), Pose(*log["f405"][tick]))
        if tick == 0:
            loc.initialize(sample, Pose(*data["seed"]))
        elif not loc.add_odom(sample):
            raise ValueError("Unexpected odom rejection")
        truth = initial.compose(Pose(*log["truth"][tick]))
        if tick in scans:
            i = scans[tick]
            np.testing.assert_allclose(data["odom"][i], log["f405"][tick])
            np.testing.assert_allclose(data["truth"][i], [truth.x, truth.y, truth.yaw])
            scan = Scan(t, math.pi/2, -math.pi/720, 0., .1, 6., data["ranges"][i])
            matches[loc.match_scan(scan, t).reason] += 1
        estimate = loc.estimate(t)
        states[estimate.status] += 1
        if estimate.status in ("degraded", "lost"):
            first_alert.setdefault(estimate.status, dict(t=t, error_mm=1000*math.hypot(
                estimate.map_T_base.x-truth.x, estimate.map_T_base.y-truth.y)))
        pose = estimate.map_T_base
        errors.append(1000*math.hypot(pose.x-truth.x, pose.y-truth.y))
        times.append(t)
    if matches.total() != len(scans):
        raise ValueError("Scan outside 100 Hz replay grid")
    return dict(max_mm=max(errors), rmse_mm=float(np.sqrt(np.mean(np.square(errors)))),
                over20_s=float(np.diff(times)[np.array(errors[:-1]) > 20].sum()),
                states=states, matches=matches, first_alert=first_alert)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--no-lost", action="store_true", help="Replay only: raise LOST limits")
    args = parser.parse_args()
    directory = args.directory
    limits = (LossLimits(lost_m=1e6, lost_rad=1e6, lost_failures=10**6,
                         lost_sigma_m=1e6, lost_sigma_rad=1e6)
              if args.no_lost else LossLimits())
    for side in ("red", "blue"):
        log = json.loads((directory / f"{side}.json").read_text())
        with np.load(directory / f"{side}-nominal.npz") as source:
            data = dict(source)
        grid = data["grid"]
        matcher = GridMatcher(grid >= 65, grid == 0, data["origin"], float(data["resolution"]))
        for method in ("fixed_gain", "ekf"):
            print(json.dumps(dict(side=side, filter=method, no_lost=args.no_lost,
                                  **replay(log, data, matcher, method, limits))),
                  flush=True)


if __name__ == "__main__":
    main()
