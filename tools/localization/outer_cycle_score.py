"""Offline scoring of one outer_axis_v1 recording against the frozen LiDAR rectangle.

Call with MAP.json RUN_DIR. No hardware access. Single legs from the earlier
split session can be scored separately, never spliced into a continuous run.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from tools.localization.f405_field_drift import read_trial, replay_counts, scan_closure
from tools.localization.outer_frame_map import load_dimensions, read_leg
from tools.localization.scan_map import relative, wrap

UNITS = np.array((1000.0, 1000.0, 180 / math.pi))
AXES = ["right", "left", "back", "front"]
OLD_J4 = 0.9881179294430763  # from the earlier inner-U lateral runs, never applied


def coverage(folder, begin, end):
    streams = {i: [] for i in ("0x304", "0x314", "0x344")}
    with (folder / "manual.jsonl").open() as src:
        for line in src:
            if '"odom_rec"' not in line:
                continue
            d = json.loads(line)["odom_rec"]
            if d["id"] in streams and begin <= d["received_monotonic_s"] <= end:
                if d["id"] == "0x314" and d["value"].get("validity", 0) & 63 != 63:
                    raise ValueError("invalid IMU sample")
                streams[d["id"]].append((d["sequence"], d["received_monotonic_s"]))
    result = {}
    for name, rows in streams.items():
        if len(rows) < 2:
            raise ValueError("missing " + name)
        seq, t = np.array(rows).T
        gap = np.diff(np.r_[begin, t, end]).max()
        if gap > 0.10 or np.any(np.diff(seq) % 2**32 != 1):
            raise ValueError("missing data or sequence discontinuity in " + name)
        result[name] = {"samples": len(t), "max_host_gap_ms": 1000 * gap}
    return result


def clock_stats(path, begin, end):
    with path.open() as src:
        timing = [
            (d["t"], d["sensor_ms"])
            for d in map(json.loads, src)
            if "ranges_mm" in d and begin <= d["t"] <= end
        ]
    t, sensor = np.array(timing).T
    sensor_dt = np.diff(sensor)
    return {
        "scans": len(t),
        "max_host_gap_ms": float(np.diff(t).max() * 1000),
        "non_increasing_device_stamps": int((sensor_dt <= 0).sum()),
        "host_minus_device_elapsed_ms": float(np.ptp(t) * 1000 - sensor_dt.sum()),
    }


def stop_pose(t, poses, interval):
    mask = (interval[0] <= t) & (t <= interval[1]) & np.isfinite(poses).all(axis=1)
    if mask.sum() < 12 or np.ptp(t[mask]) < 0.4:
        raise ValueError("no reliable XY/yaw at a checkpoint")
    p = poses[mask]
    split = np.median(p[: len(p) // 2], axis=0) - np.median(p[len(p) // 2 :], axis=0)
    if np.linalg.norm(split[:2]) > 0.005 or abs(split[2]) > math.radians(0.3):
        raise ValueError("unstable static LiDAR checkpoint")
    return np.median(p, axis=0), len(p)


def counts_check(trial, intervals):
    t0, t1 = [np.mean(interval) for interval in intervals]
    c = trial.counts
    c = c[(c[:, 0] >= t0) & (c[:, 0] <= t1)]
    if len(c) < 2 or np.diff(c[:, 1]).max() > 100000:
        raise ValueError("missing measuring wheel data")
    raw = c[:, 2:].astype(np.int64)
    delta = (raw[-1] - raw[0] + 2**31) % 2**32 - 2**31
    yaw = np.interp(c[:, 1], trial.poses[:, 1], trial.poses[:, 4])
    nominal = replay_counts(raw, yaw)
    raw[:, 0] = 0
    fixed = replay_counts(raw, yaw)
    return {
        "J4_J5_J6_counts": delta.tolist(),
        "replay_xy_mm": nominal.tolist(),
        "old_J4_xy_mm": (fixed + OLD_J4 * (nominal - fixed)).tolist(),
    }


def relative_mm(start, end):
    v = relative(start, end)
    v[2] = wrap(v[2])
    return v * UNITS


def closing(a, b, p, q):
    ref = relative_mm(p, q)
    odom = relative_mm(a.pose, b.pose) / [1000.0, 1000.0, 1.0]
    icp = scan_closure(a, b)
    return {
        "map_mm_deg": ref.tolist(),
        "norm_mm": float(np.linalg.norm(ref[:2])),
        "within_30mm_2deg": bool(np.linalg.norm(ref[:2]) <= 30 and abs(ref[2]) <= 2),
        "f405_mm_deg": odom.tolist(),
        "f405_minus_map": (odom - ref).tolist(),
        "direct_scan": icp,
    }


def measure(folder, dimensions):
    t, obs, intervals = read_leg(folder)
    poses = obs.poses(dimensions)
    trial = read_trial(folder / "manual.jsonl")
    with (folder / "manual.jsonl").open() as src:
        events = [json.loads(line) for line in src if '"event"' in line]
    steps = [e for e in events if e.get("event") == "float_step"]
    ends = [e for e in events if e.get("event") == "trajectory_step_end"]
    names = [e.get("axis") for e in ends]
    if len(ends) == 1:
        raw = json.loads((folder / "plan.json").read_text())
        names = [raw["trajectory"]["route"].removeprefix("outer-test-")]
    if (
        not (names == AXES or (len(names) == 1 and names[0] in AXES))
        or [s["kind"] for s in steps] != ["rest"] + ["trajectory", "rest"] * len(ends)
        or [s["index"] for s in ends] != list(range(1, len(steps), 2))
        or not all(e["done"] for e in ends)
        or sum(e.get("event") == "manual_power_requested" for e in events) != 1
        or sum(e.get("event") == "float_profile_done" for e in events) != 1
    ):
        raise ValueError("expected one completed axis cycle or a single reference leg")
    stops = [trial.rest(*w) for w in intervals]
    checkpoints = [stop_pose(t, poses, w) for w in intervals]
    points, accepted = zip(*checkpoints)
    bounds = (intervals[0][0], intervals[-1][1])
    result = {
        "recording": "cycle" if names == AXES else "separate_leg",
        "streams": coverage(folder, *bounds),
        "lidar": clock_stats(folder / "lidar.jsonl", *bounds),
        "stops_xy_m_yaw_rad": [p.tolist() for p in points],
        "accepted_scans": accepted,
        "old_J4_scale": OLD_J4,
        "legs": [],
    }
    for i, name in enumerate(names):
        ref = relative_mm(points[i], points[i + 1])
        data, delta, _ = trial.travel(stops[i], stops[i + 1])
        odom = delta * [1.0, 1.0, 180 / math.pi]
        wheel = counts_check(trial, intervals[i : i + 2])
        motion = (t >= steps[2 * i + 1]["t"]) & (t < steps[2 * i + 2]["t"])
        result["legs"].append(
            dict(
                axis=name,
                lidar_mm_deg=ref.tolist(),
                f405_mm_deg=odom.tolist(),
                f405_minus_lidar=(odom - ref).tolist(),
                **wheel,
                replay_check_mm=data["count_check_mm"],
                motion_scans=int(motion.sum()),
                observed_xy_yaw=int((motion & np.isfinite(poses).all(axis=1)).sum()),
            )
        )
    if names == AXES:
        result["returns"] = {str(j): closing(stops[0], stops[j], points[0], points[j]) for j in (2, 4)}
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("map", type=Path)
    ap.add_argument("run", type=Path)
    args = ap.parse_args()
    result = measure(args.run, load_dimensions(args.map))
    result["map_sha256"] = hashlib.sha256(args.map.read_bytes()).hexdigest()
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
