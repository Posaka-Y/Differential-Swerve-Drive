"""Extend a static course map with two stationary views from a drive log."""

import argparse
import base64
import json
import math
import statistics
import struct
from pathlib import Path

from course_map_io import load_grid, read_metadata, write_map


def augment_map(seed_path, drive_path, lidar_path, calibration_path, out):
    data = json.loads(calibration_path.read_text())
    mapping = data["course_from_odom"]
    mount = data["body_center_to_laser"]
    seed_text, settings, (xmin, ymin), res = read_metadata(seed_path)
    width, height, old = load_grid(seed_path, settings)
    pixels = bytearray(old)
    if mount["rpy_rad"][:2] != [0, 0]:
        raise ValueError("only planar LiDAR mounts are supported")
    with lidar_path.open() as file:
        meta = json.loads(file.readline())
        scans = [r for l in file if "ranges_mm" in (r := json.loads(l))]
    with drive_path.open() as source:
        drive = [json.loads(line) for line in source]
    phases = {r["phase"]: r["t"] for r in drive if r.get("event") == "auto_phase"}
    odom = [row["odom_rec"] for row in drive if "odom_rec" in row]
    gen = data["odom_generation"]
    if not odom or not all(
        all(row.get(k) == v for k, v in gen.items()) for row in odom
    ):
        raise ValueError("missing ODOM records or mismatched ODOM generation")

    def cell(x, y):
        return math.floor((x - xmin) / res), math.floor((y - ymin) / res)

    def inside(x, y):
        return 0 <= x < width and 0 <= y < height

    def ray(a, b):
        x, y = a
        q, r = b
        dx, dy = abs(q - x), -abs(r - y)
        sx, sy = 1 if x < q else -1, 1 if y < r else -1
        error = dx + dy
        while (x, y) != b:
            yield x, y
            twice = 2 * error
            if twice >= dy:
                error += dy
                x += sx
            if twice <= dx:
                error += dx
                y += sy

    def rotate(yaw, x, y):
        c, s = math.cos(yaw), math.sin(yaw)
        return c * x - s * y, s * x + c * y

    def build_patch(end):
        nearby = [
            r["value"]
            for r in odom
            if end - 1.0 <= r["received_monotonic_s"] <= end - 0.2
        ]
        if len(nearby) <= 30:
            raise ValueError("need more than 30 stationary ODOM samples")
        if not all(
            r["validity"] == 63
            and abs(r["vx_mps"]) < 0.005
            and abs(r["vy_mps"]) < 0.005
            and abs(r["yaw_degps"]) < 1
            for r in nearby
        ):
            raise ValueError("stationary ODOM window is moving or invalid")
        x, y, yaw = (
            statistics.median(r[k] for r in nearby) for k in ("x_mm", "y_mm", "yaw_deg")
        )
        cx, cy = rotate(mapping["yaw_rad"], x / 1000, y / 1000)
        heading = math.radians(yaw) + mapping["yaw_rad"]
        lx, ly = rotate(heading, *mount["xyz_m"][:2])
        sx, sy = cx + mapping["x_m"] + lx, cy + mapping["y_m"] + ly
        window = [r for r in scans if end - 1.0 <= r["t"] <= end - 0.2]
        training = window[::2]
        if len(training) <= 10:
            raise ValueError("need more than 10 scans per stationary window")
        values = [
            struct.unpack(f"<{meta['n_ranges']}h", base64.b64decode(r["ranges_mm"]))
            for r in training
        ]
        start = cell(sx, sy)
        if not inside(*start):
            raise ValueError("LiDAR origin is outside the grid")
        free, occupied = set(), set()
        for i, col in enumerate(zip(*values)):
            valid = [v for v in col if 100 <= v <= 12000]
            if len(valid) * 2 < len(values):
                continue
            distance = statistics.median(valid) / 1000
            angle = (
                meta["angle_min"]
                + i * meta["angle_increment"]
                + heading
                + mount["rpy_rad"][2]
            )
            endpoint = cell(
                sx + distance * math.cos(angle), sy + distance * math.sin(angle)
            )
            if inside(*endpoint):
                occupied.add(endpoint)
            free.update(q for q in ray(start, endpoint) if inside(*q))
        return (
            {
                "scan_times": [r["t"] for r in training],
                "laser_pose": [sx, sy, heading + mount["rpy_rad"][2]],
            },
            free,
            occupied,
        )

    frees, homes = set(), set()
    metadata = {}
    for name, phase in [("start", "out"), ("turn", "back")]:
        metadata[name], free, occupied = build_patch(phases[phase])
        frees.update(free)
        homes.update(occupied)
    counts = {"free": 0, "occupied": 0}
    for mode, cells, value in [("occupied", homes, 0), ("free", frees, 254)]:
        for x, y in cells:
            index = (height - 1 - y) * width + x
            if pixels[index] == 205:
                pixels[index] = value
                counts[mode] += 1
    write_map(out, width, height, bytes(pixels), seed_text)
    metadata["new_cells"] = counts
    metadata["registration"] = (
        "F405 provisional course anchor; original observed cells preserved"
    )
    metadata["excluded_scan_times"] = sorted(
        t for key in ("start", "turn") for t in metadata[key]["scan_times"]
    )
    (out / "augmentation.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(counts, "excluded scans", len(metadata["excluded_scan_times"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=Path, required=True, help="course map YAML")
    parser.add_argument(
        "--drive", type=Path, required=True, help="recorded drive JSONL"
    )
    parser.add_argument(
        "--lidar", type=Path, required=True, help="recorded LiDAR JSONL"
    )
    parser.add_argument(
        "--calibration",
        type=Path,
        required=True,
        help="course transform and LiDAR mount JSON",
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="new output directory"
    )
    args = parser.parse_args()
    try:
        augment_map(args.seed, args.drive, args.lidar, args.calibration, args.output)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
