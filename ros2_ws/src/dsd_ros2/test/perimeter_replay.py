"""Retain study 6's scoring and additionally replay the map correction at a moving pivot."""
import argparse
import cmath
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np

from dsd_ros2.planner_node import MapWindow, Reference
from tools.localization import benchmark_perimeter as bench
from tools.localization.core import Localizer
from tools.localization.perimeter import CappedHalf, PerimeterMatcher, ProjectedFusion


def review(data, matcher, fusion):
    snapshots = []

    class Recorded(Localizer):
        def match_scan(self, scan, now):
            m = super().match_scan(scan, now)
            snapshots.append((now, self.map_T_odom, self.last_match, self.partial, m.reason))
            return m

    with patch.object(bench, "Localizer", Recorded):
        result = bench.replay(data, matcher, fusion=fusion)
    if not snapshots:
        return result

    stamps, poses, _, _, _, start, ends, *_ = data
    index = 0
    window = None
    first_loss = None
    peak = live = yaw = 0.
    suspect = False

    class Pivot:
        def sample(self, t):
            return Reference(point, 0j, 0j, 0j, heading, 0., 0.)

    for t in np.arange(start, ends[-1], .020):
        while index < len(snapshots) and snapshots[index][0] <= t:
            _, transform, last, partial, reason = snapshots[index]
            if reason.startswith("suspect"):
                suspect = True
            if reason.startswith("accepted"):
                suspect = False
            index += 1
        if not index or last is None or t-last > .35 or partial or suspect:
            if first_loss is None:
                first_loss = round(t-start, 3)
        if not index:
            continue
        # No commanded map path in the old logs. Use the observed body as virtual setpoint.
        od = bench.Pose(*(np.interp(t, stamps, a) for a in poses.T))
        pose = transform.compose(od)
        point, heading = complex(pose.x, pose.y), pose.yaw
        inverse = transform.inverse()
        target = complex(inverse.x, inverse.y), inverse.yaw
        current = window.at(t) if window else target
        window = MapWindow(Pivot(), t, current, target)
        offset, angle = window.at(t+.02)
        step = 1000 * abs(offset + cmath.exp(1j*angle)*point - window.anchor)
        peak = max(peak, step)
        yaw = max(yaw, abs(angle-current[1])*180/np.pi)
        if first_loss is None:
            live = max(live, step)
    result.update(first_loss=first_loss, handoff=[live, peak, yaw],
                  suspect=sum(r[-1].startswith("suspect") for r in snapshots))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--models", nargs="+", default=["guard"])
    args = parser.parse_args()
    for folder in args.folders:
        data = bench.load(folder)
        print(folder.name, flush=True)
        for mode in args.models:
            line = PerimeterMatcher(bench.SIZE, guarded=mode == "guard")
            matcher = None if mode == "odom" else bench.grid() if mode == "grid" else line
            fusion = {"cap": CappedHalf(), "ekf": ProjectedFusion()}.get(mode)
            print(mode, json.dumps(review(data, matcher, fusion)), flush=True)
