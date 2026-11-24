"""Extend a course map from a recorded F405/LiDAR round trip."""

import argparse
import base64
import bisect
import csv
import itertools
import json
import math
import statistics
from pathlib import Path

from course_map_io import load_grid, positive_float, read_metadata, write_map


def rotation(yaw, x, y):
    c, s = math.cos(yaw), math.sin(yaw)
    return c * x - s * y, s * x + c * y


def build_map(
    seed_path,
    drive_path,
    lidar_path,
    calibration_path,
    out,
    *,
    survey_path=None,
    resolution=None,
    wall_csv=None,
    run_name,
):
    import numpy as np

    yaml, settings, (xmin, ymin), source_resolution = read_metadata(seed_path)
    width, height, pixels = load_grid(seed_path, settings)
    if survey_path is None:
        resolution = source_resolution
        old = np.frombuffer(pixels, dtype=np.uint8).reshape(height, width)[::-1]
    else:
        width = math.ceil(round(width * source_resolution / resolution, 8))
        height = math.ceil(round(height * source_resolution / resolution, 8))
        old = np.full((height, width), 205, dtype=np.uint8)

    cal = json.loads(calibration_path.read_text())
    mount = cal["body_center_to_laser"]
    mapping = cal["course_from_odom"]
    if mount["rpy_rad"][:2] != [0, 0]:
        raise ValueError("only planar LiDAR mounts are supported")
    with drive_path.open() as source:
        drive = [json.loads(line) for line in source]
    legs = {row["phase"]: row["t"] for row in drive if row.get("event") == "auto_phase"}
    odom = [row["odom_rec"] for row in drive if "odom_rec" in row]
    if len(odom) < 2 or not all(
        all(row.get(key) == value for key, value in cal["odom_generation"].items())
        for row in odom
    ):
        raise ValueError("insufficient ODOM records or mismatched ODOM generation")
    capture = [(row["capture_us"] - odom[0]["capture_us"]) / 1e6 for row in odom]
    receipt = [row["received_monotonic_s"] for row in odom]
    if not all(b > a for a, b in itertools.pairwise(capture)):
        raise ValueError("ODOM capture clock must increase strictly")
    slope = statistics.linear_regression(capture, receipt).slope
    if not 0.998 < slope < 1.002:
        raise ValueError(f"ODOM-to-host clock drift outside 0.2%: {slope}")
    offset = statistics.median(y - slope * x for x, y in zip(capture, receipt))
    times = [slope * x + offset for x in capture]

    def cells(x, y):
        ix = np.floor((x - xmin) / resolution).astype(int)
        iy = np.floor((y - ymin) / resolution).astype(int)
        valid = (ix >= 0) & (ix < width) & (iy >= 0) & (iy < height)
        return np.unique(iy[valid] * width + ix[valid])

    def cast(sx, sy, x, y, max_range):
        dx, dy = x - sx, y - sy
        distance = np.hypot(dx, dy)
        ends = cells(x, y)
        march = np.arange(0, max_range, resolution / 2)
        # The survey maps keep a 25 mm exclusion before hit points at every resolution.
        rays, steps = np.nonzero(march[None, :] < distance[:, None] - 0.025)
        ratio = march[steps] / distance[rays]
        clear = cells(sx + ratio * dx[rays], sy + ratio * dy[rays])
        return ends, np.setdiff1d(clear, ends, assume_unique=True)

    if survey_path is not None:
        survey = json.loads(survey_path.read_text())
        pose = cal["laser_pose"]
        endpoints = np.asarray(survey["median_endpoints_m"])
        endpoints = endpoints[np.linalg.norm(endpoints, axis=1) >= 0.10]
        x, y = rotation(pose["yaw_rad"], *endpoints.T)
        ends, clear = cast(
            pose["x_m"], pose["y_m"], x + pose["x_m"], y + pose["y_m"], 12
        )
        old.ravel()[clear] = 254
        old.ravel()[ends] = 0

    wall_data = None
    if wall_csv is not None:
        wall_rows = {direction: [] for direction in ("out", "back")}
        with wall_csv.open() as source:
            for row in csv.DictReader(source):
                if row["run"] == run_name:
                    wall_rows[row["direction"]].append(
                        tuple(
                            float(row[key])
                            for key in (
                                "host_s",
                                "wall_y_error_mm",
                                "wall_angle_error_deg",
                            )
                        )
                    )
        wall_data = [np.asarray(wall_rows[direction]) for direction in ("out", "back")]
        if any(not len(rows) for rows in wall_data):
            raise ValueError(
                f"wall CSV has no observations for both directions of {run_name!r}"
            )

    scan_count = [0, 0]
    hit = np.zeros((2, old.size), dtype=np.uint32)
    free = np.zeros_like(hit)
    corrections = []
    with lidar_path.open() as src:
        meta = json.loads(src.readline())
        angles = (
            meta["angle_min"] + np.arange(meta["n_ranges"]) * meta["angle_increment"]
        )
        last = [-math.inf, -math.inf]
        for line in src:
            scan = json.loads(line)
            if "ranges_mm" not in scan:
                continue
            t = scan["t"]
            if legs["out"] <= t < legs["dwell_out"]:
                leg = 0
            elif legs["back"] <= t < legs["dwell_back"]:
                leg = 1
            else:
                continue
            if t - last[leg] < 0.18:
                continue
            j = bisect.bisect_right(times, t)
            if not 0 < j < len(times) or times[j] - times[j - 1] > 0.055:
                continue
            a, b = odom[j - 1]["value"], odom[j]["value"]
            if a["validity"] != 63 or b["validity"] != 63:
                continue
            f = (t - times[j - 1]) / (times[j] - times[j - 1])
            x, y = ((a[k] + f * (b[k] - a[k])) / 1000 for k in ("x_mm", "y_mm"))
            heading = (
                math.radians(a["yaw_deg"])
                + f
                * math.remainder(math.radians(b["yaw_deg"] - a["yaw_deg"]), math.tau)
                + mapping["yaw_rad"]
            )
            x, y = rotation(mapping["yaw_rad"], x, y)
            lx, ly = rotation(heading, *mount["xyz_m"][:2])
            sx, sy = x + mapping["x_m"] + lx, y + mapping["y_m"] + ly
            ranges = (
                np.frombuffer(
                    base64.b64decode(scan["ranges_mm"], validate=True), dtype="<i2"
                )
                / 1000
            )
            valid = (ranges >= 0.1) & (ranges <= meta["max_range_used"])
            distance = ranges[valid]
            angle = angles[valid] + heading + mount["rpy_rad"][2]
            if wall_data is not None:
                wall = wall_data[leg]
                window = wall[np.abs(wall[:, 0] - t) <= 0.30]
                if len(window) < 10:
                    continue
                dy, degrees = np.median(window[:, 1:], axis=0)
                sy -= dy / 1000
                angle -= math.radians(degrees)
                corrections.append((dy, degrees))
            c, s = np.cos(angle), np.sin(angle)
            if survey_path is None:
                # This path extends an existing seed and retains its one-cell exclusion.
                ends = cells(sx + distance * c, sy + distance * s)
                march = np.arange(0, meta["max_range_used"], resolution / 2)
                rays, steps = np.nonzero(
                    march[None, :] < distance[:, None] - resolution
                )
                lengths = march[steps]
                clear = cells(sx + lengths * c[rays], sy + lengths * s[rays])
                clear = np.setdiff1d(clear, ends, assume_unique=True)
            else:
                ends, clear = cast(
                    sx, sy, sx + distance * c, sy + distance * s, meta["max_range_used"]
                )
            hit[leg, ends] += 1
            free[leg, clear] += 1
            last[leg] = t
            scan_count[leg] += 1

    occupied = np.all((hit >= 3) & (hit >= free), axis=0).reshape(old.shape)
    unobstructed = np.all((free >= 3) & (free >= 4 * hit), axis=0).reshape(old.shape)
    unknown = old == 205
    added_hit = unknown & occupied
    added_free = unknown & unobstructed
    if min(scan_count) <= 100:
        raise ValueError(
            f"need more than 100 usable scans in each direction: {scan_count}"
        )
    if np.any(added_hit & added_free):
        raise ValueError("inconsistent occupancy classification")
    grid = old.copy()
    grid[added_hit] = 0
    grid[added_free] = 254

    write_map(
        out,
        width,
        height,
        grid[::-1].tobytes(),
        yaml,
        resolution if survey_path is not None else None,
    )
    summary = {
        "resolution_m": resolution,
        "scan_counts": scan_count,
        "max_range_m": meta["max_range_used"],
        "added_occupied": int(added_hit.sum()),
        "added_free": int(added_free.sum()),
        "old_observed": int((~unknown).sum()),
        "conflicts_with_seed_free": int((occupied & (old == 254)).sum()),
        "conflicts_with_seed_occupied": int((unobstructed & (old == 0)).sum()),
        "host_fit_residual_p95_ms": statistics.quantiles(
            [abs(a - b) * 1000 for a, b in zip(times, receipt)], n=20
        )[-1],
        "registration": "provisional course transform; interpolated F405 capture clock evaluated at scan receipt",
    }
    if corrections:
        lateral, yaw = np.median(np.asarray(corrections), axis=0)
        summary.update(
            registration="F405 course x; y and yaw aligned to the surveyed right wall using a ±0.30 s median",
            lateral_correction_median_mm=float(lateral),
            yaw_correction_median_deg=float(yaw),
        )
    summary["source_run"] = run_name
    (out / "mapping-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary)


def cli(*, rebuild=False, wall_aligned=False, argv=None, description=__doc__):
    parser = argparse.ArgumentParser(description=description)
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
    parser.add_argument(
        "--run-name", help="source run identifier (default: drive log parent)"
    )
    if rebuild:
        parser.add_argument(
            "--survey",
            type=Path,
            required=True,
            help="reference survey JSON with median endpoints",
        )
        parser.add_argument(
            "--resolution",
            type=positive_float,
            required=True,
            help="new grid cell size in meters",
        )
    if wall_aligned:
        parser.add_argument(
            "--wall-csv",
            type=Path,
            required=True,
            help="right-wall registration samples",
        )
    args = parser.parse_args(argv)
    try:
        build_map(
            args.seed,
            args.drive,
            args.lidar,
            args.calibration,
            args.output,
            survey_path=getattr(args, "survey", None),
            resolution=getattr(args, "resolution", None),
            wall_csv=getattr(args, "wall_csv", None),
            run_name=args.run_name or args.drive.resolve().parent.name,
        )
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    cli()
