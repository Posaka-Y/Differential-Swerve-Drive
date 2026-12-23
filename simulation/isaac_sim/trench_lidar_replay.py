"""Open-loop estimator check on one stored Isaac lane. Does not re-control the robot."""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

import numpy as np

from trench_night_plan import LocalPlan
from trench_lidar import LaserFeedback


def replay(path, index):
    lane = json.loads(path.with_suffix(".json").read_text())["lanes"][index]
    lane["seed"] = 20261223
    with np.load(path) as data:
        trace = data["trace"][index]
        meta = json.loads(str(data["meta"]))
        stop = meta["closed"][index]
        if meta["failed"][index] or stop.get("rest_fault") or stop["reason"] != "settled":
            raise ValueError("expected a completed lane")
    plan = LocalPlan(lane)
    laser = LaserFeedback(plan, lane)
    status = {}
    mouth = (plan.plan.home.real-5.038)*1000
    entries = iter((3, 4, 2, 1))
    prev = 0.
    rows = []
    for i, row in enumerate(trace[:len(stop["phase"])]):
        tick = round(row[0]*1000)
        laser.sense(tick, row[1]*.001, row[2]*.001, math.radians(row[3])+math.pi/2)
        sample = trace[max(0, i-laser.lag//10)]
        odom = sample[4]*.001, sample[5]*.001, math.radians(sample[6])
        laser.update(tick, odom, status)
        if prev < mouth <= row[1]:
            estimate = laser.core.map_T_odom.compose(laser.core.history[-1].pose)
            truth = trace[max(0, i-laser.lag//10), 2]
            rows.append((next(entries), tick, round(abs(sample[5]-truth), 3),
                         round(abs((estimate.y-plan.plan.home.imag)*1000+truth), 3)))
        prev = row[1]
    if len(rows) != 4:
        raise ValueError("expected four entries")
    print(status, file=sys.stderr)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["entry", "tick_ms", "odom_abs_y_mm", "localized_abs_y_mm"])
    writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("npz", type=Path)
    parser.add_argument("--lane", type=int, default=0)
    args = parser.parse_args()
    replay(args.npz, args.lane)
