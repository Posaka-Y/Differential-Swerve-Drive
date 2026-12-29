"""Offline LiDAR reference for the rectangular outer timber frame (inner U removed).

No drive plan, F405 positions or dead reckoning enter the fit. Only the events
marking the time window are taken from manual.jsonl. All geometry is in metres
and radians in the frame of the four walls. A heading hint resolves the initial
90-degree ambiguity. This is an empirical reference, not an obstacle map.
"""

import argparse
import base64
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from tools.localization.core import rotate
from tools.localization.f405_floor_check import windows
from tools.localization.scan_map import scan_frames
from tools.localization.timber_lines import TimberSegment

MOUNT = (0.275, 0.0)
FIT = (("01-stage", 0), ("02-lap1-left", 0), ("03-lap1-right", 180))
CHECK = (("04-lap2-right", 0), ("05-lap2-left", 180))
# Distances are from the chassis centre towards +X, -X, +Y and -Y.
SCHEMA = "outer-timber-rectangle-v1"


@dataclass
class Observations:
    yaw: np.ndarray
    distance: np.ndarray
    rms: np.ndarray
    support: np.ndarray
    span: np.ndarray

    def strong(self, span=1.0):
        return (self.support >= 60) & (self.span >= span) & (self.rms < 0.012)

    def separation(self, axis):
        pair = slice(2 * axis, 2 * axis + 2)
        good = self.strong()[:, pair].all(axis=1)
        return self.distance[good, pair].sum(axis=1)

    def poses(self, dimensions):
        """Unknown axes stay NaN, even if a previous scan did observe them."""
        length, width = dimensions
        x, back, left, right = self.distance.T
        good = self.strong(0.70)
        # Long range peaks can belong to a parallel reflector beyond the timber.
        # A strong near face is sufficient along X. Use both sides for Y.
        front_ok, back_ok = (good[:, :2] & (self.distance[:, :2] <= 2.2)).T
        side_ok = good[:, 2:].all(axis=1) & (np.abs(left + right - width) <= 0.025)
        along = np.where(front_ok, length / 2 - x, np.where(back_ok, back - length / 2, np.nan))
        across = np.where(side_ok, (right - left) / 2, np.nan)
        yaw = np.where(good.any(axis=1), self.yaw, np.nan)
        return np.column_stack((along, across, yaw))


def _peak_mask(distance, selected):
    """Find a dominant 50 mm band, then fit its points without quantizing the result."""
    count = len(distance)
    bins = np.floor(np.clip(distance, 0.0, 7.0) * 100).astype(int)
    bins += np.arange(count)[:, None] * 720
    votes = np.bincount(bins[selected], minlength=count * 720).reshape(count, 720)
    acc = votes.cumsum(axis=1)
    peak = np.argmax(acc[:, 5:] - acc[:, :-5], axis=1)
    return selected & (np.abs(distance - (peak[:, None] + 3.5) * 0.01) < 0.028)


def _walls(points, yaw, masks):
    """Fit signed wall distances and a common small yaw correction."""
    xy = rotate(points, yaw[:, None])
    result = []
    for axis, sign, mask in zip((0, 0, 1, 1), (1, -1, 1, -1), masks):
        u = xy[:, :, axis] * sign
        v = xy[:, :, 1 - axis] * sign * (1 if axis == 0 else -1)
        n = mask.sum(axis=1)
        mean = (u * mask).sum(axis=1) / n.clip(1)
        du = u - mean[:, None]
        dv = v - ((v * mask).sum(axis=1) / n.clip(1))[:, None]
        rms = np.sqrt(((du**2) * mask).sum(axis=1) / n.clip(1))
        moment = ((dv**2) * mask).sum(axis=1)
        slope = ((du * dv) * mask).sum(axis=1) / moment.clip(1e-6)
        span = np.where(mask, v, -np.inf).max(axis=1) - np.where(mask, v, np.inf).min(axis=1)
        result.append((mean, rms, n, span.clip(0), slope, moment))
    return np.array(result).transpose(1, 2, 0)


def _observe_batch(ranges, bearings, heading):
    keep = np.abs(bearings) < math.radians(98)
    angle = bearings[keep]
    r = ranges[:, keep]
    valid = (r > 0.30) & (r < 7.0)
    xy = np.where(valid, r, 0.0)[:, :, None] * np.stack((np.cos(angle), np.sin(angle)), axis=1) + MOUNT
    # Estimate wall orientation modulo 90 degrees from short line tangents.
    delta = xy[:, 14:] - xy[:, :-14]
    chord = np.linalg.norm(delta, axis=2)
    ok = valid[:, 7:-7] & valid[:, 14:] & valid[:, :-14] & (chord > 0.025) & (chord < 0.45)
    theta = np.arctan2(delta[:, :, 1], delta[:, :, 0])
    sine = (np.sin(4 * theta) * ok).sum(axis=1)
    cosine = (np.cos(4 * theta) * ok).sum(axis=1)
    oriented = np.hypot(sine, cosine) >= 30
    # Empty scans must not turn a subsequent wall into its perpendicular.
    yaw = np.full(len(r), heading, dtype=float)
    if oriented.any():
        phi = -np.arctan2(sine[oriented], cosine[oriented])
        yaw[oriented] = np.unwrap(np.r_[4 * heading, phi])[1:] / 4
    pitch = (theta + yaw[:, None] + np.pi / 4) % (np.pi / 2) - np.pi / 4
    ok &= oriented[:, None] & (np.abs(pitch) < math.radians(12))
    yaw -= (ok * pitch).sum(axis=1) / ok.sum(axis=1).clip(1)
    points = xy[:, 7:-7]
    aligned = rotate(points, yaw[:, None])
    normal_x = np.abs(np.cos(theta + yaw[:, None])) < 0.3
    masks = []
    for axis, sign in ((0, 1), (0, -1), (1, 1), (1, -1)):
        distance = aligned[:, :, axis] * sign
        selected = ok & (normal_x if axis == 0 else ~normal_x) & (distance > 0.30)
        masks.append(_peak_mask(distance, selected))
    *_, slope, moment = _walls(points, yaw, masks)
    weight = moment**0.7
    yaw += (slope.clip(-0.05, 0.05) * weight).sum(axis=1) / weight.sum(axis=1).clip(1e-5)
    d, rms, support, span, _, _ = _walls(points, yaw, masks)
    yaw[~oriented] = np.nan
    return yaw, d, rms, support, span


def observe(ranges, bearings, heading_rad=0.0):
    ranges, bearings = np.asarray(ranges), np.asarray(bearings)
    if (
        bearings.shape != (1081,)
        or ranges.ndim != 2
        or ranges.shape[1] != len(bearings)
        or not len(ranges)
        or not math.isfinite(heading_rad)
        or not np.allclose(bearings, np.linspace(-0.75 * np.pi, 0.75 * np.pi, 1081), atol=1e-6)
    ):
        raise ValueError("expected full level 270 degree scans and an initial heading")
    batches = []
    for start in range(0, len(ranges), 192):
        out = _observe_batch(ranges[start : start + 192], bearings, heading_rad)
        good = out[0][np.isfinite(out[0])]
        if good.size:
            heading_rad = good[-1]
        batches.append(out)
    return Observations(*(np.concatenate(field) for field in zip(*batches)))


def level_scans(folder):
    """Cache full scans from the inverted URG logger, preserving host and device time."""
    path = folder / "lidar.jsonl"
    if path.exists():
        return path
    with TemporaryDirectory(dir=folder) as tmp, (folder / "lidar-raw.jsonl").open() as raw:
        header = json.loads(next(raw))
        if header.get("mount_inverted") is not True or header.get("ranges_order") != "raw_sensor":
            raise ValueError("expected raw inverted URG data")
        last, geometry = None, None
        staged = Path(tmp) / "level"
        with staged.open("w") as out:
            for line in raw:
                row = json.loads(line)
                r = np.array(row["raw_ranges_mm"][::-1])
                if len(r) != 1081:  # possible interrupted scan at shutdown
                    continue
                inc = row["angle_increment_rad"]
                start = -(row["angle_min_rad"] + 1080 * inc)
                if last is None:
                    geometry = (start, inc)
                    print(
                        json.dumps(
                            {
                                "event": "lidar_start",
                                "mount_inverted": True,
                                "ranges_frame": "level_laser",
                                "mount_yaw_deg": 0,
                                "n_ranges": 1081,
                                "angle_min": start,
                                "angle_increment": inc,
                            }
                        ),
                        file=out,
                    )
                elif row["t"] <= last or (start, inc) != geometry:
                    raise ValueError("scan clock or angular geometry changed")
                valid = (r >= header["range_min_mm"]) & (r <= min(32767, header["range_max_mm"]))
                packed = base64.b64encode(np.where(valid, r, -1).astype("<i2").tobytes()).decode()
                print(
                    json.dumps({"t": row["t"], "sensor_ms": row["sensor_ms"], "ranges_mm": packed}), file=out
                )
                last = row["t"]
        if last is None:
            raise ValueError("no complete scans")
        path.hardlink_to(staged)
    return path


def read_leg(folder, heading_deg=0.0):
    with (folder / "manual.jsonl").open() as stream:
        events = [
            json.loads(line) for line in stream if '"float_step"' in line or '"float_profile_done"' in line
        ]
    start, stops = windows(events)
    if not stops:
        raise ValueError("no ending rest")
    with level_scans(folder).open() as stream:
        h = json.loads(next(stream))
        if (
            h.get("event") != "lidar_start"
            or h.get("mount_inverted") is not True
            or h.get("ranges_frame") != "level_laser"
            or h.get("mount_yaw_deg") != 0
            or h.get("n_ranges") != 1081
        ):
            raise ValueError("unexpected scanner mount or scan format")
        rays = h["angle_min"] + np.arange(1081) * h["angle_increment"]
        rows = scan_frames(stream, 1081, start[0], list(stops.values())[-1][1])
    t = np.array([stamp for stamp, _ in rows])
    if len(t) < 12 or np.any(np.diff(t) <= 0.0) or np.any(np.diff(t) > 0.25):
        raise ValueError("too few scans, duplicate stamp or gap in heading track")
    obs = observe([r for _, r in rows], rays, math.radians(heading_deg))
    return t, obs, [start, *stops.values()]


def segments(dimensions):
    x, y = np.asarray(dimensions) * 0.5
    return [
        TimberSegment("front", (x, -y), (x, y), (-1.0, 0.0), "front"),
        TimberSegment("back", (-x, y), (-x, -y), (1.0, 0.0), "front"),
        TimberSegment("left", (x, y), (-x, y), (0.0, -1.0), "side"),
        TimberSegment("right", (-x, -y), (x, -y), (0.0, 1.0), "side"),
    ]


def run_set(root, keys):
    legs = [read_leg(root / name, heading) for name, heading in keys]
    spans = [np.concatenate([o.separation(i) for _, o, _ in legs]) for i in (0, 1)]
    if min(map(len, spans)) < 20:
        raise ValueError("insufficient opposing faces for both dimensions")
    return legs, spans


def statistics(legs, spans, keys, dimensions):
    stats = {}
    for axis, (d, size) in enumerate(zip(spans, dimensions)):
        diff = (d - size) * 1000
        stats["XY"[axis]] = {
            "scans": len(d),
            "median_mm": float(np.median(diff)),
            "median_abs_mm": float(np.median(abs(diff))),
            "p95_abs_mm": float(np.percentile(abs(diff), 95)),
            "by_run": {k: len(o.separation(axis)) for (k, _), (_, o, _) in zip(keys, legs)},
        }
    return stats


def build(root):
    legs, spans = run_set(root, FIT)
    dims = [round(float(np.median(a)), 3) for a in spans]
    stamps, obs, bounds = legs[0]
    homes = obs.poses(dims)[stamps <= bounds[0][1]]
    home = homes[np.isfinite(homes).all(axis=1)]
    if len(home) < 12:
        raise ValueError("no observable initial A")
    return {
        "schema": SCHEMA,
        "frame": "rectangle_center_X_toward_front_Y_left_yaw_ccw",
        "dimensions_m": dims,
        "segments": [asdict(s) for s in segments(dims)],
        "laser_xy_m": MOUNT,
        "A_xy_m_yaw_rad": np.median(home, axis=0).tolist(),
        "use": "offline_reference_only",
        "surveyed": False,
        "fit_separation_error": statistics(legs, spans, FIT, dims),
    }


def load_dimensions(path):
    data = json.loads(path.read_text())
    dims = data["dimensions_m"]
    if (
        data["schema"] != SCHEMA
        or data["laser_xy_m"] != list(MOUNT)
        or len(dims) != 2
        or not all(math.isfinite(z) and z > 0 for z in dims)
        or data["segments"] != json.loads(json.dumps([asdict(s) for s in segments(dims)]))
    ):
        raise ValueError("invalid map or inconsistent geometry")
    return dims


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=("build", "check"))
    ap.add_argument("root", type=Path)
    ap.add_argument("map", type=Path)
    args = ap.parse_args()
    if args.command == "build":
        result = build(args.root)
        with args.map.open("x") as out:
            print(json.dumps(result, indent=2, allow_nan=False), file=out)
    else:
        dims = load_dimensions(args.map)
        print(json.dumps(statistics(*run_set(args.root, CHECK), CHECK, dims), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
