"""Replay the same recorded LiDAR/F405 observations against candidate maps."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from .scan_map import (Odometry, ScanModel, compose, icp, key_poses, load_map,
                       neighbor_keys, read_metadata, relative, scan_frames, tile_cache)


def prepare(folder, mount, *, local_seed=False, static_only=False):
    with (folder / "drive.jsonl").open() as stream:
        rows = [json.loads(line) for line in stream]
    begin = next(r for r in rows if r.get("event") in ("origin_return_started", "map_roundtrip_started"))
    final_turn = next(r for r in rows if r.get("event") == "origin_return_phase"
                      and r.get("phase") == "face_origin" and r.get("leg", "return") == "return")
    off = next(r for r in rows if r.get("event") == "rc_stop_confirmed")
    end = next(r for r in rows if r.get("event") == "point_goal_end")
    odom = [r["odom_rec"] for r in rows if r.get("odom_rec", {}).get("id") == "0x304"
            and r["odom_rec"]["value"]["validity"] & 63 == 63]
    generations = {(r["boot"], r["frame_epoch"], r["config_revision"]) for r in odom}
    if len(generations) != 1:
        raise ValueError(f"{folder.name}: expected a single F405 generation")
    values = [r["value"] for r in odom]
    # The hardware acquisition clock is stable and preserves gaps that packet
    # arrival timestamps can otherwise compress when USB batches messages.
    capture = np.array([r["capture_us"] - odom[0]["capture_us"] for r in odom]) * 1e-6
    receive = np.array([r["received_monotonic_s"] for r in odom])
    if len(capture) < 2 or (np.diff(capture) <= 0).any():
        raise ValueError(f"{folder.name}: non-monotonic or missing F405 samples")
    slope = np.polyfit(capture, receive, 1)[0]
    if not .998 < slope < 1.002:
        raise ValueError(f"{folder.name}: F405 clock fit outside expected range")
    times = capture * slope + np.median(receive - capture * slope)
    poses = np.array([(v["x_mm"] / 1000, v["y_mm"] / 1000, np.deg2rad(v["yaw_deg"])) for v in values])
    odom = Odometry(times, poses)
    initial = odom.at(begin["t"])
    if initial is None:
        raise ValueError(f"{folder.name}: start lacks F405 coverage")
    map_from_odom = compose(np.array(begin["pose"]), relative(initial, np.zeros(3)))
    with (folder / "lidar.jsonl").open() as stream:
        header = json.loads(next(stream))
        scans = scan_frames(stream, header["n_ranges"], begin["t"], off["t"] + 2.6)
    if header["ranges_frame"] != mount["ranges_frame"] or header["mount_yaw_deg"] != mount["leveled_yaw_deg"]:
        raise ValueError(f"{folder.name}: scan axes differ from the map")
    model = ScanModel(header["angle_min"] + header["angle_increment"] * np.arange(header["n_ranges"]),
                      np.array(mount["translation_xy_m"]), "reverse", .01875, -.0125)
    before, after, moving = [], [], []
    next_moving = begin["t"]
    for stamp, ranges in scans:
        if final_turn["t"] - .32 <= stamp <= final_turn["t"]:
            target = before
        elif off["t"] + .40 <= stamp <= off["t"] + 2.6:
            target = after
        elif not static_only and stamp < off["t"] and stamp >= next_moving:
            target = moving
            next_moving = stamp + .30
        else:
            continue
        estimated = odom.at(stamp + model.time_offset_s)
        if estimated is None:
            continue
        points = model.coordinates(stamp, ranges, odom, estimated)
        if points is None:
            continue
        span = np.linalg.norm(points[2:] - points[:-2], axis=1)
        usable = (ranges > .35) & (ranges < 8.) & (np.abs(model.bearing) <= np.deg2rad(95))
        keep = usable[:-2] & usable[1:-1] & usable[2:] & (span > .001) & (span < .14)
        seed = (np.array(final_turn["pose"]) if target is before else np.array(end["pose"])) if local_seed else (
            compose(map_from_odom, estimated))
        target.append((seed, points[1:-1][keep]))
    return dict(before=before, after=after, travel_and_turns=moving)


def evaluate(keys, windows):
    poses = key_poses(keys)
    tiles = tile_cache(keys)
    results = {}
    centers = {}
    for label, samples in windows.items():
        used = []
        residuals = []
        reasons = Counter()
        for seed, points in samples:
            indices = neighbor_keys(poses, seed[:2], 1.75, len(keys))
            pose, rms, reason = icp(tiles(indices), points, seed, correction_m=.14, correction_rad=.08)
            reasons[reason] += 1
            if pose is not None:
                used.append(pose)
                residuals.append(1000 * rms)
        centers[label] = np.median(used, axis=0) if used else None
        results[label] = dict(total=len(samples), accepted=len(used), reasons=dict(reasons),
                              rms_median_mm=float(np.median(residuals)) if residuals else None)
    before, after = centers["before"], centers["after"]
    results["apparent_turn_shift_mm"] = float(1000 * np.linalg.norm(after[:2] - before[:2])) if (
        after is not None and before is not None) else None
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="append", type=Path, required=True)
    parser.add_argument("--map", action="append", type=Path, required=True)
    parser.add_argument("--static-local-seed", action="store_true",
                        help="Use the same live neighborhood seed for each map, with only the stopped windows")
    args = parser.parse_args()
    metadata = [read_metadata(prefix) for prefix in args.map]
    reference_mount = metadata[0]["mount"]
    if any(item["mount"] != reference_mount for item in metadata):
        parser.error("all maps must use the same LiDAR mount")
    windows = {run.name: prepare(run, reference_mount, local_seed=args.static_local_seed,
                                 static_only=args.static_local_seed) for run in args.run}
    output = {}
    for prefix, item in zip(args.map, metadata):
        keys = load_map(prefix, item)
        output[prefix.parent.name] = {name: evaluate(keys, ws) for name, ws in windows.items()}
    print(json.dumps(output, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
