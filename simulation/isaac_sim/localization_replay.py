"""Shadow localization on an existing mapped right-wall PhysX run."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from .course_map import CourseMap
from .right_wall_straight import prepare_runner
from tools.localization.core import GridMatcher, Localizer, Odom, Pose, Scan


def read_rows(path):
    with path.open() as stream:
        for line in stream:
            yield json.loads(line)


def pose_deg(values):
    return Pose(*values[:2], math.radians(values[2]))


def replay(run, map_path, source):
    report = json.loads((run / "summary.json").read_text())
    metadata, lidar = report["map"], report["lidar"]
    with TemporaryDirectory() as scratch:
        prepare_runner(source, Path(scratch), build_bridge=False)
        from lidar_wall_capture import decode_ranges

        course = CourseMap.load(map_path or Path(metadata["path"]), metadata["start"], metadata["laser_pose"])
    start, mount = pose_deg(course.start), pose_deg(course.mount)
    matcher = GridMatcher(course.occupied, course.known_free, course.origin, course.resolution)
    localizer = Localizer(matcher, mount)
    generation = (1, 0, 0)
    results = Counter()
    errors = {"odom_only": [], "lidar_fused": []}
    traces = read_rows(run / "map_straight/timeline.jsonl")
    scans = read_rows(run / "map_straight/lidar.jsonl")
    scan_row = next(scans, None)
    first = None
    for row in traces:
        t = row["t"]
        truth = pose_deg((row["x_m"], row["y_m"], row["yaw_deg"]))
        # Synthetic fallback until the Sim has independent F405 wheel/gyro translation.
        sample = Odom(t, generation, Pose(1.03 * truth.x + .0035 * t,
                                          1.03 * truth.y - .0025 * t,
                                          truth.yaw + math.radians(.14 * t)))
        if first is None:
            first = start.compose(sample.pose.inverse())
            localizer.initialize(sample, start)
        else:
            localizer.add_odom(sample)

        while scan_row is not None and scan_row["t"] + .060 <= t:
            scan = Scan(scan_row["t"], lidar["angle_min"], lidar["angle_increment"], 0.,
                        .10, 6., decode_ranges(scan_row["ranges_mm"]))
            result = localizer.match_scan(scan, t)
            results[result.reason] += 1
            scan_row = next(scans, None)

        estimate = localizer.estimate(t)
        truth = start.compose(truth)
        for name, pose in (("odom_only", first.compose(sample.pose)), ("lidar_fused", estimate.map_T_base)):
            errors[name].append((math.hypot(pose.x - truth.x, pose.y - truth.y),
                                 math.degrees(math.remainder(pose.yaw - truth.yaw, math.tau))))
    if not errors["odom_only"]:
        raise ValueError("Empty PhysX trajectory")

    def summarize(samples):
        xy, yaw = np.array(samples).T
        return dict(xy_rmse_m=float(np.sqrt(np.mean(xy ** 2))), xy_peak_m=float(xy.max()),
                    yaw_rmse_deg=float(np.sqrt(np.mean(yaw ** 2))))

    return dict(samples=len(errors["odom_only"]), injected_scan_latency_s=.060,
                scan_results=dict(results), **{name: summarize(rows) for name, rows in errors.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="right_wall_straight output directory for a mapped run")
    parser.add_argument("--map", type=Path, help="Override the map YAML path stored in the run summary")
    parser.add_argument("--source", type=Path, help="Checkout containing the real runner map and scan codecs")
    args = parser.parse_args()
    summary = replay(args.run, args.map, args.source)
    print(json.dumps(summary, indent=2, allow_nan=False))
    counts = summary["scan_results"]
    return 0 if counts.get("accepted") or counts.get("accepted_partial") else 1


if __name__ == "__main__":
    raise SystemExit(main())
