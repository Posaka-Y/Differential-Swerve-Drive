"""Compare stationary windows, without using camera or LiDAR to direct travel."""

import csv
import json
import math
from pathlib import Path

import numpy as np

from tools.constants.robot_constants import ODOMETRY
from tools.localization.scan_map import Keyframe, ScanModel, icp, make_tile


def windows(path, start, end):
    with (path / "cam/tape_baseline.csv").open() as f:
        cam = list(csv.DictReader(f))
    with (path / "lidar-raw.jsonl").open() as f:
        header = json.loads(next(f))
        if header["ranges_order"] != "raw_sensor" or not header["mount_inverted"]:
            raise ValueError("Unexpected LiDAR mounting")
        scans = [json.loads(line) for line in f]
    model = ScanModel(
        np.linspace(-0.75 * math.pi, 0.75 * math.pi, 1081),
        np.asarray(ODOMETRY["lidar_link"]["xyz_m"][:2]),
    )

    def sample(lo, hi):
        rows = [
            r
            for r in cam
            if lo <= float(r["host_mono_s"]) <= hi
            and r["detected"] == "1"
            and r["cross_detected"] == "1"
        ]
        laser = [r["raw_ranges_mm"][::-1] for r in scans if lo <= r["t"] <= hi]
        tape = None
        if len(rows) >= 5:
            tape = np.median(
                [
                    [
                        float(r[k])
                        for k in (
                            "x_err_mm",
                            "y_err_mm",
                            "yaw_err_deg",
                            "cross_yaw_deg",
                        )
                    ]
                    for r in rows
                ],
                axis=0,
            )
        cloud = None
        if len(laser) >= 5:
            ranges = np.median(laser, axis=0) * 0.001
            cloud = model.cloud(ranges, model.coordinates(0.0, ranges, None))
        return tape, cloud, [len(rows), len(laser)]

    a, ref, n0 = sample(*start)
    b, target, n1 = sample(*end)
    out = {
        "samples_camera_lidar": [n0, n1],
        "camera_tape_delta_mm_deg": None,
        "lidar_delta_mm_deg": None,
    }
    if a is not None and b is not None:
        # Keep the image convention; the signs and lever arm differ from base_link.
        out["camera_tape_delta_mm_deg"] = (b - a).tolist()
        out["camera_start_mm_deg"] = a.tolist()
        out["camera_end_mm_deg"] = b.tolist()
    if (
        ref is not None
        and target is not None
        and min(len(ref[0]), len(target[0])) >= 60
    ):
        pose, rms, reason = icp(
            make_tile([Keyframe(np.zeros(3), *ref)]), target[0], np.zeros(3)
        )
        out["lidar_fit"] = reason
        if pose is not None:
            out["lidar_delta_mm_deg"] = [
                pose[0] * 1000,
                pose[1] * 1000,
                math.degrees(pose[2]),
            ]
            out["lidar_residual_mm"] = rms * 1000
    return out


def check(path):
    with (path / "lidar-raw.jsonl").open() as f:
        next(f)
        t = [json.loads(line)["t"] for line in f]
    with (path / "cam/tape_baseline.csv").open() as f:
        c = [float(r["host_mono_s"]) for r in csv.DictReader(f)]
    a, b = max(c[0], t[0]), min(c[-1], t[-1])
    if b - a < 2:
        raise ValueError("Need at least two seconds of concurrent camera and LiDAR")
    return windows(path, (a, a + 1), (b - 1, b))


def score(path):
    from tools.tape_cycle import relative

    result = json.loads((path / "result.json").read_text())
    w = result["windows"]
    if not result["completed"] or not result["off"]:
        raise ValueError("Interrupted run")
    report = windows(path, w["start"], w["home"])
    with (path / "samples.jsonl").open() as f:
        records = [json.loads(line) for line in f]
    stops = []
    for phase in ("start", "turn", "home"):
        lo, hi = w[phase]
        poses = [
            r["odometry"] for r in records if lo <= r["t"] <= hi and r.get("odometry")
        ]
        if len(poses) < 5:
            raise ValueError("Missing stationary samples")
        stops.append(np.median(poses, axis=0))
    for label, pose in zip(("turn", "return"), stops[1:]):
        x, y, yaw = relative(stops[0], pose)
        report["odom_" + label + "_mm_deg"] = [1000 * x, 1000 * y, yaw]
    (path / "score.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    return report


if __name__ == "__main__":
    import sys

    print(json.dumps(check(Path(sys.argv[1])), allow_nan=False))
