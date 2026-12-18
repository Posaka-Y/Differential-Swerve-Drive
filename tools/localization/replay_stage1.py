"""Replay amcl-corridor/{red,blue}.json with corresponding nominal Nav2 NPZ."""
import argparse
from contextlib import nullcontext
from collections import Counter
import json
import math
from pathlib import Path

import numpy as np

from .ekf import EkfConfig
from .core import GridMatcher, Localizer, LossLimits, Odom, Pose, Scan


class TraceEkf(EkfConfig):
    def __init__(self, row):
        super().__init__()
        self.row = row

    def update(self, cov, match):
        result = super().update(cov, match)
        if result is None:
            _, innovation, _, s = self.observation(cov, match)
            self.row.update(innovation=innovation.tolist(), S=s.tolist(),
                            nis=float(innovation @ np.linalg.solve(s, innovation)))
        return result


def replay(log, data, matcher, method, limits=LossLimits(), trace=None):
    nees = []
    row = {}
    config = TraceEkf(row) if trace else EkfConfig()
    loc = Localizer(matcher, Pose(*data["laser"]), limits, filter=method, ekf=config)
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
        row.clear()
        row["t"] = t
        if tick in scans:
            i = scans[tick]
            np.testing.assert_allclose(data["odom"][i], log["f405"][tick])
            np.testing.assert_allclose(data["truth"][i], [truth.x, truth.y, truth.yaw])
            scan = Scan(t, math.pi/2, -math.pi/720, 0., .1, 6., data["ranges"][i])
            match = loc.match_scan(scan, t)
            matches[match.reason] += 1
            row["match"] = match.reason
        estimate = loc.estimate(t)
        states[estimate.status] += 1
        if estimate.status in ("degraded", "lost"):
            first_alert.setdefault(estimate.status, dict(t=t, error_mm=1000*math.hypot(
                estimate.map_T_base.x-truth.x, estimate.map_T_base.y-truth.y)))
        pose = estimate.map_T_base
        errors.append(1000*math.hypot(pose.x-truth.x, pose.y-truth.y))
        times.append(t)
        if loc.ekf:
            e = np.array([pose.x-truth.x, pose.y-truth.y,
                          math.remainder(pose.yaw-truth.yaw, math.tau)])
            p = estimate.covariance
            nees.append(float(e @ np.linalg.solve(p, e)))
            if trace:
                row.update(status=estimate.status, error=e.tolist(),
                           sigma=np.sqrt(np.diag(p)).tolist(), nees=nees[-1])
                print(json.dumps(row), file=trace)
    if matches.total() != len(scans):
        raise ValueError("Scan outside 100 Hz replay grid")
    return dict(max_mm=max(errors), rmse_mm=float(np.sqrt(np.mean(np.square(errors)))),
                over20_s=float(np.diff(times)[np.array(errors[:-1]) > 20].sum()),
                nees_mean=float(np.mean(nees)) if nees else None,
                nees_p95=float(np.percentile(nees, 95)) if nees else None,
                states=states, matches=matches, first_alert=first_alert)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--no-lost", action="store_true", help="Replay only: raise LOST limits")
    parser.add_argument("--trace-dir", type=Path, help="EKF JSONL in SI units (x,y,yaw)")
    args = parser.parse_args()
    if args.trace_dir:
        args.trace_dir.mkdir(parents=True, exist_ok=True)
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
            trace = nullcontext()
            if args.trace_dir and method == "ekf":
                suffix = "-no-lost" if args.no_lost else ""
                trace = (args.trace_dir / f"{side}{suffix}.jsonl").open("w")
            with trace as stream:
                result = replay(log, data, matcher, method, limits, stream)
            print(json.dumps(dict(side=side, filter=method, no_lost=args.no_lost,
                                  **result)),
                  flush=True)


if __name__ == "__main__":
    main()
