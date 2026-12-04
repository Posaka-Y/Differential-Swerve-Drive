"""Build, match and plot fixed point-cloud maps from recorded runs.

Run from the repository root with `python -m tools.localization.scan_map`.
`build --mode linear` (default, schema 1) maps the outbound leg of a straight
round trip. `build --mode free` (schema 2) maps in-place turns and free motion
in 2D, optionally merging extra runs. `plot` renders a saved map to PNG.
Scan times are centered at LiDAR host reception time plus the configured offset.
The beam offsets are centered on that time, unlike the first-beam convention
of core.Scan.
"""

import argparse
import base64
from collections import Counter
from dataclasses import dataclass
import csv
import gzip
import json
import math
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from tools.localization.core import rotate


MOUNT_FIELDS = ("id", "translation_xy_m", "leveled_yaw_deg", "ranges_frame")
WINDOWS = {
    "auto_origin": (-0.85, -0.20),
    "auto_leg_end": (0.35, 0.85),
    "straight_end": (-0.85, -0.20),
}
CSV_FIELDS = (
    "t_s", "f405_x_mm", "f405_y_mm", "status", "reject_reason",
    "x_mm", "y_mm", "yaw_deg", "residual_mm",
)
# lidar_start fields that every run merged into one free map must share.
HEADER_FIELDS = ("event", "ranges_frame", "mount_yaw_deg", "n_ranges", "angle_min", "angle_increment")


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def mount_fields(mount):
    if not isinstance(mount, dict):
        raise ValueError("missing confirmed LiDAR mount profile")
    ident, translation, yaw, frame = (mount.get(key) for key in MOUNT_FIELDS)
    if not isinstance(ident, str) or not ident.strip():
        raise ValueError("mount id must be a nonempty string")
    if not isinstance(translation, list) or len(translation) != 2 or not all(map(finite, translation)):
        raise ValueError("mount translation_xy_m must contain two finite numbers")
    if not finite(yaw) or yaw != 0 or frame != "level_laser":
        raise ValueError("mount must use leveled_yaw_deg=0 and ranges_frame=level_laser")
    return ident, translation, yaw, frame


def confirm_mount(profiles, run_id, header, map_mount=None):
    if not isinstance(profiles, dict):
        raise ValueError("mount confirmation must be a dictionary keyed by run ID")
    mount = profiles.get(run_id)
    fields = mount_fields(mount)
    if map_mount is not None and fields != mount_fields(map_mount):
        raise ValueError("confirmed LiDAR mount does not match the map mount")
    yaw = header.get("mount_yaw_deg")
    if header.get("event") != "lidar_start" or header.get("ranges_frame") != fields[3] or not finite(yaw) or yaw != fields[2]:
        raise ValueError("lidar_start header does not match the confirmed mount")
    return mount


def relative(start, end):
    """Express end poses in the coordinate system of start."""
    xy = rotate(end[..., :2] - start[:2], -start[2])
    yaw = end[..., 2] - start[2]
    return np.concatenate((xy, np.expand_dims(yaw, -1)), axis=-1)


@dataclass
class Odometry:
    stamps: np.ndarray
    poses: np.ndarray

    def at(self, time):
        """Interpolate one or many times; return None if any pose is unavailable."""
        if len(self.stamps) < 2:
            return None
        time = np.asarray(time)
        if np.any((time < self.stamps[0]) | (time > self.stamps[-1])):
            return None
        right = np.searchsorted(self.stamps, time)
        right = np.clip(right, 1, len(self.stamps) - 1)
        left = right - 1
        width = self.stamps[right] - self.stamps[left]
        if np.any(width > 0.065):
            return None
        fraction = (time - self.stamps[left]) / width
        return self.poses[left] + fraction[..., None] * (self.poses[right] - self.poses[left])


def read_odometry(path):
    """Read F405 pose records on the host's reception monotonic clock."""
    opener = gzip.open if path.suffix == ".gz" else open
    events = {}
    observations = []
    seen = set()
    with opener(path, "rt", encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            event = row.get("event")
            if event in WINDOWS and row.get("leg", "out") == "out" and finite(row.get("t")):
                events[event] = row["t"]
            record = row.get("odom_rec")
            if not isinstance(record, dict) or record.get("id") != "0x304":
                continue
            stamp = record.get("received_monotonic_s")
            if not finite(stamp):
                raise ValueError(f"{path}:{line_no}: F405 pose requires finite received_monotonic_s")
            generation = tuple(record.get(key) for key in ("boot", "frame_epoch", "config_revision"))
            if not all(type(value) is int for value in generation):
                continue
            sequence = record.get("sequence")
            key = ("0x304", generation, sequence if type(sequence) is int else stamp)
            if key in seen:
                continue
            seen.add(key)
            value = record.get("value")
            if not isinstance(value, dict):
                continue
            validity = value.get("validity")
            pose = tuple(value.get(key) for key in ("x_mm", "y_mm", "yaw_deg"))
            if type(validity) is int and validity & 7 == 7 and all(map(finite, pose)):
                observations.append((stamp, generation, pose))

    if "auto_origin" not in events:
        raise ValueError("roundtrip log is missing auto_origin")
    origin_time = events["auto_origin"]
    closest = min(observations, key=lambda row: abs(row[0] - origin_time), default=None)
    if closest is None or abs(closest[0] - origin_time) > 0.08:
        raise ValueError("no valid F405 pose within 0.08 s of auto_origin")
    samples = {}
    for stamp, generation, pose in observations:
        if generation == closest[1]:
            samples.setdefault(stamp, pose)
    stamps = np.array(sorted(samples))
    poses = np.array([samples[stamp] for stamp in stamps], dtype=float)
    poses[:, :2] *= 0.001
    poses[:, 2] = np.unwrap(np.deg2rad(poses[:, 2]))
    odom = Odometry(stamps, poses)
    origin = odom.at(origin_time)
    if origin is None:
        raise ValueError("cannot interpolate F405 pose at auto_origin")
    odom.poses = relative(origin, poses)
    return events, odom


def read_odometry_free(path):
    """Read the longest valid F405 pose generation without requiring run events.

    Poses stay in the F405 frame; `rebase_free` later moves them to the run origin
    once the LiDAR time range is known.
    """
    opener = gzip.open if path.suffix == ".gz" else open
    events = {}
    samples = {}
    seen = set()
    with opener(path, "rt", encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            event = row.get("event")
            if event in WINDOWS and row.get("leg", "out") == "out" and finite(row.get("t")):
                events[event] = row["t"]
            record = row.get("odom_rec")
            if not isinstance(record, dict) or record.get("id") != "0x304":
                continue
            stamp = record.get("received_monotonic_s")
            if not finite(stamp):
                raise ValueError(f"{path}:{line_no}: F405 pose requires finite received_monotonic_s")
            generation = tuple(record.get(key) for key in ("boot", "frame_epoch", "config_revision"))
            if not all(type(value) is int for value in generation):
                continue
            sequence = record.get("sequence")
            key = ("0x304", generation, sequence if type(sequence) is int else stamp)
            if key in seen:
                continue
            seen.add(key)
            value = record.get("value")
            if not isinstance(value, dict):
                continue
            validity = value.get("validity")
            pose = tuple(value.get(key) for key in ("x_mm", "y_mm", "yaw_deg"))
            if type(validity) is int and validity & 7 == 7 and all(map(finite, pose)):
                samples.setdefault(generation, {}).setdefault(stamp, pose)

    if not samples:
        raise ValueError("log has no valid F405 pose")
    # Most samples wins; dictionaries keep first-seen order, so ties pick the earliest generation.
    chosen = max(samples.values(), key=len)
    stamps = np.array(sorted(chosen))
    poses = np.array([chosen[stamp] for stamp in stamps], dtype=float)
    poses[:, :2] *= 0.001
    poses[:, 2] = np.unwrap(np.deg2rad(poses[:, 2]))
    return events, Odometry(stamps, poses)


def rebase_free(events, odom, frames):
    """Fix the free-mode origin/end times and express poses relative to the origin."""
    if not frames:
        raise ValueError("LiDAR log has no scans")
    t_start = max(odom.stamps[0], frames[0][0])
    t_end = min(odom.stamps[-1], frames[-1][0])
    if not t_start < t_end:
        raise ValueError("F405 poses and LiDAR scans do not overlap in time")
    origin_t = events.get("auto_origin", t_start)
    end_t = events.get("straight_end", t_end)
    if not origin_t < end_t:
        raise ValueError("run end is not after the run origin")
    origin = odom.at(origin_t)
    if origin is None:
        raise ValueError("cannot interpolate F405 pose at the run origin")
    return Odometry(odom.stamps, relative(origin, odom.poses)), float(origin_t), float(end_t)


@dataclass(frozen=True)
class ScanModel:
    bearing: np.ndarray
    translation: np.ndarray
    deskew: str = "off"
    scan_duration_s: float = 0.01875
    time_offset_s: float = 0.0

    def coordinates(self, stamp, ranges, odom, center=None):
        """Convert the original beam array into points in the scan-center base frame."""
        directions = np.column_stack((np.cos(self.bearing), np.sin(self.bearing)))
        points = ranges[:, None] * directions + self.translation
        if self.deskew == "off":
            return points
        center_time = stamp + self.time_offset_s
        if center is None:
            center = odom.at(center_time)
        if center is None:
            return None
        direction = 1 if self.deskew == "forward" else -1
        beam_times = center_time + direction * self.scan_duration_s * np.linspace(-0.5, 0.5, len(ranges))
        beam_poses = odom.at(beam_times)
        if beam_poses is None:
            return None
        motion = relative(center, beam_poses)
        return rotate(points, motion[:, 2]) + motion[:, :2]

    def localization_returns(self, ranges, points, *, max_range_m=6.0):
        """Reject a lone reflection bracketed by four returns on the same local wall."""
        good = (ranges > .35) & (ranges < max_range_m) & (np.abs(self.bearing) <= np.deg2rad(95))
        outer_left, left, middle, right, outer_right = (
            points[:-4], points[1:-3], points[2:-2], points[3:-1], points[4:])
        chord = right - left
        span = np.linalg.norm(chord, axis=1)
        direction = chord / np.maximum(span[:, None], .001)
        normal = np.column_stack((-direction[:, 1], direction[:, 0]))
        left_support = outer_left - left
        right_support = outer_right - right
        offset = middle - left
        along = np.einsum("ij,ij->i", offset, direction)
        # Support must continue on both sides. This keeps corners and nearby
        # multi-beam objects from being treated as isolated wall outliers.
        bracketed = (
            good[:-4] & good[1:-3] & good[2:-2] & good[3:-1] & good[4:]
            & (span > .001) & (span < .14) & (along > 0) & (along < span)
            & (np.linalg.norm(left_support, axis=1) < .070)
            & (np.linalg.norm(right_support, axis=1) < .070)
            & (np.einsum("ij,ij->i", left_support, direction) < 0)
            & (np.einsum("ij,ij->i", right_support, direction) > 0)
            & (np.abs(np.einsum("ij,ij->i", left_support, normal)) <= .008)
            & (np.abs(np.einsum("ij,ij->i", right_support, normal)) <= .008)
        )
        good[2:-2] &= ~(bracketed & (np.abs(np.einsum("ij,ij->i", offset, normal)) > .025))
        return good

    def cloud(self, ranges, points, *, max_range_m=6.0):
        good = self.localization_returns(ranges, points, max_range_m=max_range_m)
        tangent = points[2:] - points[:-2]
        span = np.linalg.norm(tangent, axis=1)
        keep = good[:-2] & good[1:-1] & good[2:] & (span > 0.001) & (span < 0.14)
        tangent = tangent[keep]
        normals = np.column_stack((-tangent[:, 1], tangent[:, 0])) / span[keep, None]
        return points[1:-1][keep], normals


def scan_frames(stream, count, start, end):
    frames = []
    for line in stream:
        if not line.strip():
            continue
        row = json.loads(line)
        packed = row.get("ranges_mm")
        if not packed:
            continue
        stamp = row.get("t")
        if not finite(stamp):
            raise ValueError("LiDAR scan requires a finite host monotonic t")
        if start <= stamp <= end:
            raw = base64.b64decode(packed, validate=True)
            if len(raw) != 2 * count:
                raise ValueError("LiDAR scan does not match lidar_start n_ranges")
            frames.append((stamp, np.frombuffer(raw, dtype="<i2") * 0.001))
    return sorted(frames, key=lambda frame: frame[0])


def window_bounds(event, events):
    low, high = WINDOWS[event]
    return events[event] + low, events[event] + high


def stationary_cloud(frames, event, events, model, odom):
    if event not in events:
        return None
    low, high = window_bounds(event, events)
    ranges_in_window, points_in_window = [], []
    for stamp, ranges in frames:
        if low <= stamp <= high:
            points = model.coordinates(stamp, ranges, odom)
            if points is not None:
                ranges_in_window.append(ranges)
                points_in_window.append(points)
    if len(points_in_window) < 5:
        return None
    ranges = np.median(ranges_in_window, axis=0)
    points = (model.coordinates(0, ranges, odom) if model.deskew == "off"
              else np.median(points_in_window, axis=0))
    cloud = model.cloud(ranges, points)
    return cloud if len(cloud[0]) else None


def voxel(points, normals):
    _, indices = np.unique(np.floor(points / 0.008).astype(np.int64), axis=0, return_index=True)
    return points[indices], normals[indices]


@dataclass
class Keyframe:
    pose: np.ndarray
    points: np.ndarray
    normals: np.ndarray


def make_tile(keyframes):
    points = np.concatenate([rotate(key.points, key.pose[2]) + key.pose[:2] for key in keyframes])
    normals = np.concatenate([rotate(key.normals, key.pose[2]) for key in keyframes])
    points, normals = voxel(points, normals)
    return points, normals, cKDTree(points)


def plane_system(tile, points, pose):
    world, normals, tree = tile
    rotated = rotate(points, pose[2])
    distances, indices = tree.query(rotated + pose[:2])
    keep = distances < 0.09
    if not len(points) or np.count_nonzero(keep) / len(points) < 0.6:
        return None, "overlap"
    index = indices[keep]
    rotated = rotated[keep]
    normal = normals[index]
    residual = np.einsum("ij,ij->i", rotated + pose[:2] - world[index], normal)
    jacobian = np.column_stack((normal, normal[:, 1] * rotated[:, 0] - normal[:, 0] * rotated[:, 1]))
    weights = (1 + (residual / 0.008) ** 2) ** -0.25
    delta, _, _, singular = np.linalg.lstsq(jacobian * weights[:, None], -residual * weights, rcond=None)
    if len(singular) < 3 or singular[0] == 0 or singular[-1] / singular[0] < 0.035:
        return None, "geometry"
    return (delta, float(np.sqrt(np.mean(residual ** 2)))), "ok"


def icp(tile, points, initial, *, correction_m=0.060, correction_rad=0.05):
    """Point-to-plane ICP with the prototype correspondence and robust weighting."""
    pose = initial.copy()
    for _ in range(14):
        system, reason = plane_system(tile, points, pose)
        if system is None:
            return None, None, reason
        delta, _ = system
        pose += delta
        if np.linalg.norm(delta) < 0.00003:
            break
    translation = np.linalg.norm(pose[:2] - initial[:2])
    yaw = abs(pose[2] - initial[2])
    if translation > 0.18 or yaw > 0.09:
        return None, None, "bounds"
    system, reason = plane_system(tile, points, pose)
    if system is None:
        return None, None, reason
    _, rms = system
    if translation > correction_m or yaw > correction_rad:
        return None, None, "large_correction"
    if rms > 0.022:
        return None, None, "rms"
    return pose, rms, "ok"


def add_keyframe(keys, cloud, prior, refine, stats, tile=None):
    """Append a keyframe; `tile` overrides the default last-two-keyframe tile."""
    pose = prior
    if refine:
        corrected, _, reason = icp(make_tile(keys[-2:]) if tile is None else tile, cloud[0], prior)
        if reason == "ok":
            pose = corrected
            stats["accepted"] += 1
        else:
            stats["fallback"] += 1
    points, normals = voxel(*cloud)
    keys.append(Keyframe(pose, points, normals))


def window_closure(cloud, first_tile, start):
    if cloud is None:
        return None
    end, _, _ = icp(first_tile, cloud[0], start, correction_m=0.18, correction_rad=0.09)
    if end is None:
        return None
    x, y, yaw = relative(start, end)
    return [float(x * 1000), float(y * 1000), float(np.rad2deg(yaw))]


def build_map(events, odom, frames, model, keyframe_step_m, refine):
    if "auto_leg_end" not in events:
        raise ValueError("roundtrip log is missing outbound auto_leg_end")
    departure = stationary_cloud(frames, "auto_origin", events, model, odom)
    turnaround = stationary_cloud(frames, "auto_leg_end", events, model, odom)
    if departure is None or turnaround is None:
        raise ValueError("build requires usable departure and turnaround windows (at least 5 scans each)")

    keys = [Keyframe(np.zeros(3), *voxel(*departure))]
    stats = {"accepted": 0, "fallback": 0}
    last_x = 0.0
    for stamp, ranges in frames:
        if not events["auto_origin"] <= stamp <= events["auto_leg_end"]:
            continue
        prior = odom.at(stamp + model.time_offset_s)
        if prior is None or prior[0] - last_x < keyframe_step_m:
            continue
        points = model.coordinates(stamp, ranges, odom, prior)
        if points is None:
            continue
        cloud = model.cloud(ranges, points)
        if len(cloud[0]):
            add_keyframe(keys, cloud, prior, refine, stats)
            last_x = prior[0]

    turnaround_prior = odom.at(events["auto_leg_end"])
    if turnaround_prior is not None:
        add_keyframe(keys, turnaround, turnaround_prior, refine, stats)
    arrival = stationary_cloud(frames, "straight_end", events, model, odom)
    return keys, stats, window_closure(arrival, make_tile(keys[:1]), keys[0].pose)


def wrap(angle):
    return (angle + np.pi) % (2 * np.pi) - np.pi


def compose(base, local):
    """Express a pose given in the base frame in the parent frame of base."""
    return np.r_[rotate(local[:2], base[2]) + base[:2], base[2] + local[2]]


def neighbor_keys(poses, center, radius, limit, required=None):
    """Select keyframes near center in 2D: nearest first, ties newest first.

    Falls back to the nearest two when none lies within radius. `required` is
    always included. The sorted index tuple doubles as the tile cache key.
    """
    xy = poses[:, :2]
    near = cKDTree(xy).query_ball_point(center, radius)
    if not near:
        near = np.atleast_1d(cKDTree(xy).query(center, k=min(2, len(xy)))[1])
    near = np.asarray(near, dtype=int)
    distance = np.round(np.linalg.norm(xy[near] - center, axis=1), 6)
    order = near[np.lexsort((-near, distance))]
    chosen = [] if required is None else [required]
    chosen += [int(index) for index in order if index != required][:max(0, limit - len(chosen))]
    return tuple(sorted(chosen))


def tile_cache(keys):
    tiles = {}

    def tile(indices):
        if indices not in tiles:
            tiles[indices] = make_tile([keys[index] for index in indices])
        return tiles[indices]
    return tile


def key_poses(keys):
    return np.array([key.pose for key in keys])


@dataclass
class FreeRun:
    name: str
    events: dict
    odom: Odometry
    frames: list
    model: ScanModel
    origin_t: float
    end_t: float

    def scans(self):
        for stamp, ranges in self.frames:
            if self.origin_t <= stamp <= self.end_t:
                yield stamp, ranges

    def scan_cloud(self, stamp, ranges):
        """Return (cloud, odom prior) for one scan, or None if unusable."""
        prior = self.odom.at(stamp + self.model.time_offset_s)
        if prior is None:
            return None
        points = self.model.coordinates(stamp, ranges, self.odom, prior)
        if points is None:
            return None
        cloud = self.model.cloud(ranges, points)
        return (cloud, prior) if len(cloud[0]) else None

    def departure(self):
        """Departure stationary window if usable, else the first usable scan after the origin."""
        cloud = stationary_cloud(self.frames, "auto_origin", self.events, self.model, self.odom)
        if cloud is not None:
            return cloud, np.zeros(3)
        for stamp, ranges in self.scans():
            result = self.scan_cloud(stamp, ranges)
            if result is not None:
                return result
        raise ValueError(f"run {self.name} has no usable scan after its origin")

    def arrival(self):
        return stationary_cloud(self.frames, "straight_end", self.events, self.model, self.odom)


class KeyframeSpacing:
    """Keyframe trigger comparing odom priors with the last accepted odom prior."""

    def __init__(self, step_m, step_rad, last=None):
        self.step_m, self.step_rad, self.last = step_m, step_rad, last

    def due(self, prior):
        return (self.last is None or np.linalg.norm(prior[:2] - self.last[:2]) >= self.step_m
                or abs(wrap(prior[2] - self.last[2])) >= self.step_rad)


def align_departure(run, keys, tiles, initial, radius, limit):
    """ICP the departure cloud to the 2D tile around initial; return the run start pose in the map."""
    cloud, departure = run.departure()
    indices = neighbor_keys(key_poses(keys), initial[:2], radius, limit)
    aligned, _, reason = icp(tiles(indices), cloud[0], compose(initial, departure),
                             correction_m=0.18, correction_rad=0.09)
    if aligned is None:
        raise ValueError(f"run {run.name} departure could not be aligned to the map: {reason}")
    return compose(aligned, relative(departure, np.zeros(3))), indices


def build_free_map(run, keyframe_step_m, keyframe_step_rad, radius, limit, refine):
    """Map every scan of a free run in 2D; return keys, stats, tile cache and self closure."""
    cloud, prior = run.departure()
    keys = [Keyframe(prior, *voxel(*cloud))]
    tiles = tile_cache(keys)
    stats = {"accepted": 0, "fallback": 0, "duplicate_skipped": 0}
    spacing = KeyframeSpacing(keyframe_step_m, keyframe_step_rad, prior)
    for stamp, ranges in run.scans():
        prior = run.odom.at(stamp + run.model.time_offset_s)
        if prior is None or not spacing.due(prior):
            continue
        result = run.scan_cloud(stamp, ranges)
        if result is None:
            continue
        cloud, prior = result
        tile = tiles(neighbor_keys(key_poses(keys), prior[:2], radius, limit, len(keys) - 1)) if refine else None
        add_keyframe(keys, cloud, prior, refine, stats, tile)
        spacing.last = prior
    closure = window_closure(run.arrival(), make_tile(keys[:1]), keys[0].pose)
    return keys, stats, tiles, closure


def extend_free_map(keys, tiles, run, initial, keyframe_step_m, keyframe_step_rad, radius, limit, refine, stats):
    """Append keyframes from an extra run, skipping poses already covered by the map."""
    start, _ = align_departure(run, keys, tiles, initial, radius, limit)
    spacing = KeyframeSpacing(keyframe_step_m, keyframe_step_rad)
    previous = None
    for stamp, ranges in run.scans():
        prior = run.odom.at(stamp + run.model.time_offset_s)
        if prior is None or not spacing.due(prior):
            continue
        result = run.scan_cloud(stamp, ranges)
        if result is None:
            continue
        cloud, prior = result
        spacing.last = prior
        pose = compose(start, prior)
        poses = key_poses(keys)
        if np.any((np.linalg.norm(poses[:, :2] - pose[:2], axis=1) < keyframe_step_m * 0.5)
                  & (np.abs(wrap(poses[:, 2] - pose[2])) < keyframe_step_rad * 0.5)):
            stats["duplicate_skipped"] += 1
            continue
        tile = tiles(neighbor_keys(poses, pose[:2], radius, limit, previous)) if refine else None
        add_keyframe(keys, cloud, pose, refine, stats, tile)
        previous = len(keys) - 1
    return start


def output_path(prefix, extension):
    return Path(f"{prefix}.{extension}")


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def save_map(prefix, keys, metadata):
    np.savez_compressed(
        output_path(prefix, "npz"),
        keyframe_poses=np.array([key.pose for key in keys]),
        points=np.concatenate([key.points for key in keys]),
        normals=np.concatenate([key.normals for key in keys]),
        offsets=np.r_[0, np.cumsum([len(key.points) for key in keys])],
    )
    write_json(output_path(prefix, "json"), metadata)


def read_metadata(prefix):
    metadata = json.loads(output_path(prefix, "json").read_text(encoding="utf-8"))
    version = metadata.get("schema_version")
    if version not in (1, 2) or type(version) is not int:
        raise ValueError("unsupported scan map schema_version")
    if version == 2 and metadata.get("map_mode") != "free":
        raise ValueError("schema_version 2 scan map must use map_mode free")
    mount_fields(metadata.get("mount"))
    return metadata


def load_map(prefix, metadata):
    with np.load(output_path(prefix, "npz"), allow_pickle=False) as data:
        poses, points, normals, offsets = (data[key] for key in ("keyframe_poses", "points", "normals", "offsets"))
    count = metadata["num_keyframes"]
    if (type(count) is not int or count < 1 or poses.shape != (count, 3)
            or points.ndim != 2 or points.shape[1] != 2 or normals.shape != points.shape
            or offsets.shape != (count + 1,) or offsets.dtype.kind not in "iu"
            or offsets[0] != 0 or offsets[-1] != len(points) or np.any(offsets[1:] <= offsets[:-1])
            or not all(np.isfinite(array).all() for array in (poses, points, normals))
            or min(poses[:, 0]) != metadata["x_min_m"] or max(poses[:, 0]) != metadata["x_max_m"]
            or (metadata["schema_version"] == 2 and (min(poses[:, 1]) != metadata["y_min_m"]
                                                     or max(poses[:, 1]) != metadata["y_max_m"]))):
        raise ValueError("invalid scan map arrays or keyframe extent")
    return [
        Keyframe(pose, points[left:right], normals[left:right])
        for pose, left, right in zip(poses, offsets[:-1], offsets[1:])
    ]


def match_scan(stamp, ranges, model, odom, start, centers, tiles):
    prior = odom.at(stamp + model.time_offset_s)
    if prior is None:
        return {"status": "odom_gap", "reject_reason": "odom_gap"}
    row = {"f405_x_mm": prior[0] * 1000, "f405_y_mm": prior[1] * 1000}
    points = model.coordinates(stamp, ranges, odom, prior)
    if points is None:
        return dict(row, status="odom_gap", reject_reason="odom_gap")
    seed = np.r_[rotate(prior[:2], start[2]) + start[:2], prior[2] + start[2]]
    if not min(centers) - 0.10 <= seed[0] <= max(centers) + 0.07:
        return dict(row, status="out_of_map", reject_reason="out_of_map")
    index = int(np.argmin(np.abs(centers - seed[0])))
    points, _ = model.cloud(ranges, points)
    pose, rms, reason = icp(tiles(index), points, seed, correction_rad=0.09)
    if pose is None:
        return dict(row, status="unreliable", reject_reason=reason)
    x, y, yaw = relative(start, pose)
    return dict(row, status="accepted", reject_reason="ok", x_mm=x * 1000, y_mm=y * 1000,
                yaw_deg=np.rad2deg(yaw), residual_mm=rms * 1000)


def sampled_frames(frames, start, end, step_s):
    """Yield the first available scan in each time bin (or every scan at step 0)."""
    previous_bin = -1
    for stamp, ranges in frames:
        if start <= stamp <= end:
            if step_s:
                time_bin = math.floor((stamp - start) / step_s)
                if time_bin == previous_bin:
                    continue
                previous_bin = time_bin
            yield stamp, ranges


def odometry_closure(events, odom):
    poses = []
    for event in ("auto_origin", "straight_end"):
        low, high = window_bounds(event, events)
        window = odom.poses[(low <= odom.stamps) & (odom.stamps <= high)]
        if not len(window):
            return None
        poses.append(np.median(window, axis=0))
    x, y, yaw = relative(*poses)
    return [float(x * 1000), float(y * 1000), float(np.rad2deg(yaw))]


def match_run(events, odom, frames, model, keys, step_s):
    first_tile = make_tile(keys[:1])
    departure = stationary_cloud(frames, "auto_origin", events, model, odom)
    if departure is None:
        raise ValueError("match requires a usable departure window (at least 5 scans)")
    start, _, reason = icp(first_tile, departure[0], keys[0].pose, correction_m=0.18, correction_rad=0.09)
    if start is None:
        raise ValueError(f"departure window could not be aligned to the map: {reason}")
    centers = np.array([key.pose[0] for key in keys])
    tiles = {}

    def tile(index):
        if index not in tiles:
            tiles[index] = make_tile(keys[max(0, index - 1):index + 2])
        return tiles[index]

    frames_to_match = sampled_frames(frames, events["auto_origin"], events["straight_end"], step_s)
    rows = [dict(t_s=stamp - events["auto_origin"],
                 **match_scan(stamp, ranges, model, odom, start, centers, tile))
            for stamp, ranges in frames_to_match]

    arrival = stationary_cloud(frames, "straight_end", events, model, odom)
    residuals = [row["residual_mm"] for row in rows if row["status"] == "accepted"]
    summary = {
        "status": dict(Counter(row["status"] for row in rows)),
        "reject_reason": dict(Counter(row["reject_reason"] for row in rows)),
        "residual_median_mm": float(np.median(residuals)) if residuals else None,
        "floor_comparison": {
            "lidar_dx_mm_dy_mm_dyaw_deg": window_closure(arrival, first_tile, start),
            "f405_dx_mm_dy_mm_dyaw_deg": odometry_closure(events, odom),
        },
    }
    return rows, summary


def match_scan_free(stamp, ranges, model, odom, start, poses, tiles, max_dist, radius, limit):
    """2D counterpart of match_scan: nearest-keyframe range check and 2D neighbor tiles."""
    prior = odom.at(stamp + model.time_offset_s)
    if prior is None:
        return {"status": "odom_gap", "reject_reason": "odom_gap"}
    row = {"f405_x_mm": prior[0] * 1000, "f405_y_mm": prior[1] * 1000}
    points = model.coordinates(stamp, ranges, odom, prior)
    if points is None:
        return dict(row, status="odom_gap", reject_reason="odom_gap")
    seed = compose(start, prior)
    if np.min(np.linalg.norm(poses[:, :2] - seed[:2], axis=1)) > max_dist:
        return dict(row, status="out_of_map", reject_reason="out_of_map")
    points, _ = model.cloud(ranges, points)
    pose, rms, reason = icp(tiles(neighbor_keys(poses, seed[:2], radius, limit)), points, seed, correction_rad=0.09)
    if pose is None:
        return dict(row, status="unreliable", reject_reason=reason)
    x, y, yaw = relative(start, pose)
    return dict(row, status="accepted", reject_reason="ok", x_mm=x * 1000, y_mm=y * 1000,
                yaw_deg=np.rad2deg(yaw), residual_mm=rms * 1000)


def match_free_run(run, keys, step_s, initial, max_dist, radius, limit):
    tiles = tile_cache(keys)
    start, first = align_departure(run, keys, tiles, initial, radius, limit)
    poses = key_poses(keys)
    rows = [dict(t_s=stamp - run.origin_t,
                 **match_scan_free(stamp, ranges, run.model, run.odom, start, poses, tiles, max_dist, radius, limit))
            for stamp, ranges in sampled_frames(run.frames, run.origin_t, run.end_t, step_s)]
    residuals = [row["residual_mm"] for row in rows if row["status"] == "accepted"]
    both = "auto_origin" in run.events and "straight_end" in run.events
    summary = {
        "status": dict(Counter(row["status"] for row in rows)),
        "reject_reason": dict(Counter(row["reject_reason"] for row in rows)),
        "residual_median_mm": float(np.median(residuals)) if residuals else None,
        "floor_comparison": {
            "lidar_dx_mm_dy_mm_dyaw_deg": window_closure(run.arrival(), tiles(first), start),
            "f405_dx_mm_dy_mm_dyaw_deg": odometry_closure(run.events, run.odom) if both else None,
        },
    }
    return rows, summary


def scan_model(header, mount, args):
    count = header.get("n_ranges")
    angle_min, increment = header.get("angle_min"), header.get("angle_increment")
    if type(count) is not int or count < 3 or not finite(angle_min) or not finite(increment) or increment == 0:
        raise ValueError("invalid lidar_start beam geometry")
    return ScanModel(angle_min + np.arange(count) * increment, np.asarray(mount["translation_xy_m"]),
                     args.deskew, args.scan_duration_s, args.time_offset_s)


def load_free_run(folder, profiles, args, map_mount=None, reference_header=None):
    """Read one run for free mode: mount check, full LiDAR log and the longest pose generation."""
    with (folder / "lidar.jsonl").open(encoding="utf-8") as stream:
        header = json.loads(next(stream, "{}"))
        mount = confirm_mount(profiles, folder.name, header, map_mount)
        if reference_header is not None and any(
                header.get(key) != reference_header.get(key) for key in HEADER_FIELDS):
            raise ValueError(f"lidar_start header of {folder.name} does not match the mapping run")
        model = scan_model(header, mount, args)
        odom_path = folder / "roundtrip.jsonl"
        if not odom_path.is_file():
            odom_path = folder / "roundtrip.jsonl.gz"
        events, odom = read_odometry_free(odom_path)
        frames = scan_frames(stream, header["n_ranges"], -math.inf, math.inf)
    odom, origin_t, end_t = rebase_free(events, odom, frames)
    return FreeRun(folder.name, events, odom, frames, model, origin_t, end_t), mount, header


def write_match(prefix, rows, summary):
    with output_path(prefix, "csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    write_json(output_path(prefix, "json"), summary)


def run_free(args, metadata):
    profiles = json.loads(args.mount_confirmed.read_text(encoding="utf-8"))
    settings = {key: getattr(args, key) for key in ("deskew", "scan_duration_s", "time_offset_s")}
    main_run, mount, header = load_free_run(args.run, profiles, args, metadata["mount"] if metadata else None)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.command == "build":
        step_rad = np.deg2rad(args.keyframe_step_deg)
        tiling = (args.tile_radius_m, args.tile_max_keyframes)
        keys, stats, tiles, closure = build_free_map(main_run, args.keyframe_step_m, step_rad, *tiling,
                                                     args.refine_keyframes)
        extra_runs = args.extra_run or []
        initials = args.extra_initial or [np.zeros(3)] * len(extra_runs)
        for folder, initial in zip(extra_runs, initials):
            extra, _, _ = load_free_run(folder, profiles, args, mount, header)
            extend_free_map(keys, tiles, extra, initial, args.keyframe_step_m, step_rad, *tiling,
                            args.refine_keyframes, stats)
        poses = key_poses(keys)
        summary = dict(schema_version=2, map_mode="free", mount=mount, mapping_run=main_run.name,
                       mapping_runs=[main_run.name] + [folder.name for folder in extra_runs],
                       x_min_m=float(poses[:, 0].min()), x_max_m=float(poses[:, 0].max()),
                       y_min_m=float(poses[:, 1].min()), y_max_m=float(poses[:, 1].max()),
                       num_keyframes=len(keys), **settings,
                       keyframe_step_m=args.keyframe_step_m, keyframe_step_deg=args.keyframe_step_deg,
                       tile_radius_m=args.tile_radius_m, tile_max_keyframes=args.tile_max_keyframes,
                       refine_keyframes=args.refine_keyframes, refine_stats=stats, self_closure_mm=closure)
        save_map(args.out, keys, summary)
    else:
        keys = load_map(args.map, metadata)
        initial = np.zeros(3) if args.initial_pose is None else args.initial_pose
        max_dist = 0.35 if args.max_keyframe_dist_m is None else args.max_keyframe_dist_m
        rows, summary = match_free_run(main_run, keys, args.step_s, initial, max_dist,
                                       metadata["tile_radius_m"], metadata["tile_max_keyframes"])
        summary.update(run=main_run.name, mapping_run=metadata["mapping_run"],
                       mapping_runs=metadata["mapping_runs"], step_s=args.step_s,
                       initial_pose=[float(initial[0]), float(initial[1]), float(np.rad2deg(initial[2]))],
                       max_keyframe_dist_m=max_dist, **settings)
        write_match(args.out, rows, summary)
    print(json.dumps(summary, ensure_ascii=False, allow_nan=False))


def plot_map(prefix, out):
    """Render a saved map (8 mm voxel cloud, keyframe arrows, origin) to PNG."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    metadata = read_metadata(prefix)
    keys = load_map(prefix, metadata)
    world = np.concatenate([rotate(key.points, key.pose[2]) + key.pose[:2] for key in keys])
    world, _ = voxel(world, world)
    poses = key_poses(keys)
    figure, axes = plt.subplots(figsize=(9, 8), layout="constrained")
    axes.scatter(world[:, 0], world[:, 1], s=1.0, c="#4a4a4a", linewidths=0, label="map points (8 mm voxel)")
    axes.quiver(poses[:, 0], poses[:, 1], np.cos(poses[:, 2]), np.sin(poses[:, 2]), color="#d1495b",
                angles="xy", scale_units="xy", scale=1 / 0.12, width=0.003, label="keyframe heading")
    axes.plot(poses[:, 0], poses[:, 1], "o", ms=2.5, color="#d1495b")
    axes.plot(0, 0, marker="+", ms=14, mew=2, color="#00798c", linestyle="none", label="origin")
    axes.set_aspect("equal", adjustable="datalim")
    axes.set_xlabel("x [m]")
    axes.set_ylabel("y [m]")
    axes.grid(alpha=0.3)
    axes.legend(loc="upper right", fontsize=8)
    axes.set_title(f"scan map ({metadata.get('map_mode', 'linear')}): "
                   f"{len(keys)} keyframes, {len(world)} points")
    out.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(out, dpi=150)
    plt.close(figure)


def run(args):
    folder = args.run
    prefix = args.out
    metadata = read_metadata(args.map) if args.command == "match" else None
    if (args.mode == "free") if args.command == "build" else metadata["schema_version"] == 2:
        return run_free(args, metadata)
    if args.command == "match" and (args.initial_pose is not None or args.max_keyframe_dist_m is not None):
        raise ValueError("--initial-pose and --max-keyframe-dist-m apply only to free (schema 2) maps")
    profiles = json.loads(args.mount_confirmed.read_text(encoding="utf-8"))
    with (folder / "lidar.jsonl").open(encoding="utf-8") as stream:
        header = json.loads(next(stream, "{}"))
        mount = confirm_mount(profiles, folder.name, header, metadata["mount"] if metadata else None)
        count = header.get("n_ranges")
        angle_min, increment = header.get("angle_min"), header.get("angle_increment")
        if type(count) is not int or count < 3 or not finite(angle_min) or not finite(increment) or increment == 0:
            raise ValueError("invalid lidar_start beam geometry")
        model = ScanModel(angle_min + np.arange(count) * increment, np.asarray(mount["translation_xy_m"]),
                          args.deskew, args.scan_duration_s, args.time_offset_s)
        odom_path = folder / "roundtrip.jsonl"
        if not odom_path.is_file():
            odom_path = folder / "roundtrip.jsonl.gz"
        events, odom = read_odometry(odom_path)
        end = events.get("straight_end")
        if args.command == "match" and end is None:
            raise ValueError("roundtrip log is missing straight_end")
        if end is None:
            end = events.get("auto_leg_end", events["auto_origin"]) + 0.85
        frames = scan_frames(stream, count, events["auto_origin"] - 0.85, end)

    settings = {key: getattr(args, key) for key in ("deskew", "scan_duration_s", "time_offset_s")}
    prefix.parent.mkdir(parents=True, exist_ok=True)
    if args.command == "build":
        keys, stats, closure = build_map(events, odom, frames, model, args.keyframe_step_m, args.refine_keyframes)
        centers = [key.pose[0] for key in keys]
        summary = dict(schema_version=1, mount=mount, mapping_run=folder.name,
                       x_min_m=min(centers), x_max_m=max(centers), num_keyframes=len(keys),
                       **settings, refine_keyframes=args.refine_keyframes, refine_stats=stats,
                       self_closure_mm=closure)
        save_map(prefix, keys, summary)
    else:
        keys = load_map(args.map, metadata)
        rows, summary = match_run(events, odom, frames, model, keys, args.step_s)
        summary.update(run=folder.name, mapping_run=metadata["mapping_run"], step_s=args.step_s, **settings)
        with output_path(prefix, "csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        write_json(output_path(prefix, "json"), summary)
    print(json.dumps(summary, ensure_ascii=False, allow_nan=False))


def pose_argument(text):
    """Parse "x,y,yaw_deg" into [x, y, yaw_rad]."""
    try:
        values = [float(part) for part in text.split(",")]
    except ValueError:
        values = []
    if len(values) != 3 or not all(map(math.isfinite, values)):
        raise argparse.ArgumentTypeError("pose must be three finite numbers: x,y,yaw_deg")
    return np.array([values[0], values[1], math.radians(values[2])])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="build a map from an outbound run")
    match = commands.add_parser("match", help="match a run against a saved map")
    plot = commands.add_parser("plot", help="render a saved map to PNG")
    plot.add_argument("--map", type=Path, required=True, help="saved map filename prefix")
    plot.add_argument("--out", type=Path, required=True, help="output PNG path")
    for command in (build, match):
        command.add_argument("--run", type=Path, required=True, help="run directory named by its run ID")
        command.add_argument("--mount-confirmed", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True, help="output filename prefix")
        command.add_argument("--deskew", choices=("off", "forward", "reverse"), default="off")
        command.add_argument("--scan-duration-s", type=float, default=0.01875)
        command.add_argument("--time-offset-s", type=float, default=0.0)
    build.add_argument("--keyframe-step-m", type=float, default=0.19)
    build.add_argument("--refine-keyframes", action=argparse.BooleanOptionalAction, default=True)
    build.add_argument("--mode", choices=("linear", "free"), default="linear")
    build.add_argument("--keyframe-step-deg", type=float, default=15.0, help="free mode heading step")
    build.add_argument("--tile-radius-m", type=float, default=1.5, help="free mode 2D tile radius")
    build.add_argument("--tile-max-keyframes", type=int, default=8, help="free mode keyframes per tile")
    build.add_argument("--extra-run", action="append", type=Path, help="free mode: merge another run")
    build.add_argument("--extra-initial", action="append", type=pose_argument,
                       help="free mode: x,y,yaw_deg start of each --extra-run (default 0,0,0)")
    match.add_argument("--map", type=Path, required=True, help="saved map filename prefix")
    match.add_argument("--step-s", type=float, default=0.0, help="select one scan per time bin (0 selects all)")
    match.add_argument("--initial-pose", type=pose_argument, default=None,
                       help="free maps: x,y,yaw_deg start pose in the map (default 0,0,0)")
    match.add_argument("--max-keyframe-dist-m", type=float, default=None,
                       help="free maps: out_of_map beyond this keyframe distance (default 0.35)")
    args = parser.parse_args(argv)
    if args.command == "plot":
        try:
            plot_map(args.map, args.out)
        except (KeyError, OSError, ValueError) as error:
            parser.exit(1, f"{parser.prog}: {error}\n")
        return
    if (not finite(args.time_offset_s) or not finite(args.scan_duration_s) or args.scan_duration_s < 0
            or (args.command == "build" and (not finite(args.keyframe_step_m) or args.keyframe_step_m <= 0))
            or (args.command == "match" and (not finite(args.step_s) or args.step_s < 0))):
        parser.error("timing and keyframe options must be finite; duration and step cannot be negative")
    if args.command == "build":
        if args.mode == "linear" and (args.extra_run or args.extra_initial):
            parser.error("--extra-run and --extra-initial require --mode free")
        if args.extra_initial and len(args.extra_initial) != len(args.extra_run or []):
            parser.error("--extra-initial must be given once per --extra-run")
        if (not finite(args.keyframe_step_deg) or args.keyframe_step_deg <= 0
                or not finite(args.tile_radius_m) or args.tile_radius_m <= 0 or args.tile_max_keyframes < 1):
            parser.error("free mode keyframe and tile options must be positive")
    if args.command == "match" and args.max_keyframe_dist_m is not None and (
            not finite(args.max_keyframe_dist_m) or args.max_keyframe_dist_m <= 0):
        parser.error("--max-keyframe-dist-m must be positive")
    try:
        run(args)
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
