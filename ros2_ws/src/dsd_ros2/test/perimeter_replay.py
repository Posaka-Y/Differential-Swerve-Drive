"""Study 6 held-out scans. Replay admission and continuation through the ROS planner."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import rclpy
from rclpy.parameter import Parameter
from std_msgs.msg import String

from dsd_ros2 import contract_msgs as cm
from dsd_ros2.planner_node import Planner
from tools.localization import benchmark_perimeter as bench
from tools.localization.core import Localizer
from tools.localization.perimeter import PerimeterMatcher


def review(data, path):
    snapshots = []

    class Recorded(Localizer):
        def match_scan(self, scan, now):
            m = super().match_scan(scan, now)
            if m.correction is not None:
                snapshots.append((now, self.map_T_odom, self.last_match, m))
            return m

    with patch.object(bench, "Localizer", Recorded):
        result = bench.replay(data, PerimeterMatcher(bench.SIZE, check_start=True))
    planner = Planner(parameter_overrides=[Parameter("control_source", value="mission"),
                                          Parameter("outer_frame_map", value=str(path))])
    try:
        result.update(continuation(data, snapshots, planner))
    finally:
        planner.destroy_node()
    return result


def continuation(data, snapshots, p):
    # No map command was recorded. A virtual map hold only tests whether planning
    # stops, not closed-loop tracking or whether the historical robot stopped.
    stamps, poses, _, _, initial, start, ends, *_ = data
    index = 0
    loss = 0
    p.chunks = SimpleNamespace(publish=lambda msg: None)
    goal = dict(boot_id=1, epoch=1, frame_id="map", stamp_ns=1_000_000_000,
                waypoints=[dict(zip(("x", "y", "yaw"), initial))])
    p.mission_update(0, goal["stamp_ns"], 1, 1, 2)
    p.plan_goal(String(data=json.dumps(goal)))
    for i, t in enumerate(np.arange(start, ends[-1], .020)):
        ns = goal["stamp_ns"] + i * 20_000_000
        while index < len(snapshots) and snapshots[index][0] <= t:
            _, transform, last, match = snapshots[index]
            index += 1
        od = bench.Pose(*(np.interp(t, stamps, a) for a in poses.T))
        p.pose_ns, p.pose = ns, (complex(od.x, od.y), float(od.yaw))
        p.pair_pose(ns, "odom", p.pose)
        if index:
            pose = transform.compose(od)
            p.pair_pose(ns, "map", (complex(pose.x, pose.y), float(pose.yaw)))
            normal = match.wall_normal_xy
            mode = cm.MODE_FULL if normal is None else cm.MODE_PARTIAL_WALL
            if t - last > Localizer.MAX_SCAN_AGE_S:
                mode = cm.MODE_LOST
                loss += 1
            p.localization_status(cm.encode_localization_status(cm.LocalizationStatusData(
                ns, "map", mode, normal is None or bool(normal[0]), normal is None or bool(normal[1]),
                mode != cm.MODE_LOST, float(match.rms_m), int(match.inliers), False)))
        p.mission_update(20000*i, ns, 1, 1, 3)
        if p.plan is None:
            return dict(interrupted_s=i*.02, lost_ticks=loss)
    return dict(interrupted_s=None, lost_ticks=loss)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    args = parser.parse_args()
    rclpy.init(args=[])
    try:
        for folder in args.folders:
            data = bench.load(folder)
            print(folder.name, flush=True)
            print("odom", json.dumps(bench.replay(data, None)), flush=True)
            print("line", json.dumps(review(data, "output/sim-review/outer-frame-20261213/map.json")),
                  flush=True)
    finally:
        rclpy.shutdown()
