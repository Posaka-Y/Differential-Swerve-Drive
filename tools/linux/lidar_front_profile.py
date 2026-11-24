"""Offline matching of raw LiDAR returns to a registered transverse profile."""

import base64
import binascii
from bisect import bisect_left
from dataclasses import dataclass
import json
import math
from pathlib import Path
from statistics import median
import struct


def pair(value):
    if (not isinstance(value, list) or len(value) != 2
            or any(type(v) not in (float, int) or not math.isfinite(v) for v in value)):
        raise ValueError('front profile coordinates and bounds must be finite pairs')
    return tuple(value)


@dataclass(frozen=True)
class Band:
    ys: tuple
    xs: tuple

    def x_at(self, y, max_gap):
        i = bisect_left(self.ys, y)
        if i == len(self.ys):
            return None
        if self.ys[i] == y:
            return self.xs[i]
        if i == 0 or self.ys[i] - self.ys[i - 1] > max_gap:
            return None
        fraction = (y - self.ys[i - 1]) / (self.ys[i] - self.ys[i - 1])
        return self.xs[i - 1] + fraction * (self.xs[i] - self.xs[i - 1])


@dataclass(frozen=True)
class FrontProfile:
    source: str
    ranges: tuple
    along: tuple
    bands: tuple
    tolerance: float
    max_gap: float
    min_points: int

    @classmethod
    def load(cls, path):
        return cls.from_json(json.loads(Path(path).read_text()))

    @classmethod
    def from_json(cls, data):
        if not isinstance(data, dict) or data.get('version') != 1:
            raise ValueError('front profile requires version 1')
        source = data.get('source')
        if not isinstance(source, str) or not source.strip():
            raise ValueError('front profile requires source and registration provenance')
        ranges = pair(data.get('range_m'))
        along = pair(data.get('along_bounds_m'))
        if not 0 < ranges[0] < ranges[1] <= 32.766 or along[0] >= along[1]:
            raise ValueError('invalid front profile range or along bounds')
        tolerance, max_gap = pair([data.get('tolerance_m', .025), data.get('max_profile_gap_m', .07)])
        min_points = data.get('min_points_per_band', 4)
        if tolerance <= 0 or max_gap <= 0 or type(min_points) is not int or min_points < 2:
            raise ValueError('invalid front profile tolerance, gap, or minimum point count')
        bands = data.get('bands')
        if not isinstance(bands, list) or len(bands) < 2:
            raise ValueError('front profile requires at least two disjoint bands')
        parsed = []
        for band in bands:
            if not isinstance(band, list) or len(band) < min_points:
                raise ValueError('each front profile band requires at least the minimum point count')
            points = sorted((pair(p) for p in band), key=lambda point: point[1])
            xs, ys = zip(*points)
            if min(xs) <= max(0, along[1]) or any(a >= b for a, b in zip(ys, ys[1:])):
                raise ValueError('front profile points must be ahead of the travel envelope and have distinct y')
            # Broadly transverse support excludes a side wall even if it enters a
            # forward sector. Compare the median positions at the two ends.
            edge = max(1, len(xs) // 4)
            dx = median(xs[-edge:]) - median(xs[:edge])
            dy = median(ys[-edge:]) - median(ys[:edge])
            if dy < .05 or abs(dx) > .5 * dy:
                raise ValueError('front profile bands need transverse support spanning at least 50 mm')
            parsed.append(Band(ys, xs))
        parsed.sort(key=lambda band: band.ys[0])
        if any(a.ys[-1] >= b.ys[0] for a, b in zip(parsed, parsed[1:])):
            raise ValueError('front profile bands overlap')
        return cls(source, ranges, along, tuple(parsed), tolerance, max_gap, min_points)

    def metadata(self):
        return dict(source=self.source, range_m=self.ranges, along_bounds_m=self.along,
                    band_y_limits_m=[(b.ys[0], b.ys[-1]) for b in self.bands],
                    tolerance_m=self.tolerance, max_profile_gap_m=self.max_gap,
                    min_points_per_band=self.min_points)

    def match(self, ranges, bearings, pose, mount, usable_range):
        """Return along displacement from the feature geometry and lateral/yaw correction."""
        _, lateral, yaw_deg = pose
        if lateral is None or yaw_deg is None:
            return None
        yaw = math.radians(yaw_deg)
        c, s = math.cos(yaw), math.sin(yaw)
        mx, my = mount
        sensor_x = c * mx - s * my
        sensor_y = s * mx + c * my + lateral / 1000
        residuals = [[] for _ in self.bands]
        range_lo, range_hi = usable_range
        along_lo, along_hi = self.along
        for distance_mm, (beam_x, beam_y) in zip(ranges, bearings):
            distance = distance_mm / 1000
            if not range_lo <= distance <= range_hi or beam_x <= 0:
                continue
            x = sensor_x + distance * (c * beam_x - s * beam_y)
            y = sensor_y + distance * (s * beam_x + c * beam_y)
            if x <= 0:
                continue
            for band, points in zip(self.bands, residuals):
                reference_x = band.x_at(y, self.max_gap)
                if reference_x is not None:
                    shift = reference_x - x
                    if along_lo <= shift <= along_hi:
                        points.append(shift)
                    break
        centers = []
        for points in residuals:
            if len(points) < self.min_points:
                continue
            center = median(points)
            inliers = [value for value in points if abs(value - center) <= self.tolerance]
            if len(inliers) >= self.min_points and len(inliers) > len(points) / 2:
                centers.append(median(inliers))
        # Do not report a shift when supported bands disagree. Equal band weight
        # keeps one dense reflector from dominating the fit.
        if len(centers) < 2 or max(centers) - min(centers) > self.tolerance:
            return None
        return (1000 * median(centers), None, None)


class FrontScanGeometry:
    def __init__(self, metadata, mount_yaw_override, profile):
        n = metadata.get('n_ranges')
        angle_min, step = pair([metadata.get('angle_min'), metadata.get('angle_increment')])
        range_min, range_max = pair([metadata.get('range_min'), metadata.get('range_max')])
        yaw = metadata.get('mount_yaw_deg', 0) if mount_yaw_override is None else mount_yaw_override
        if (type(n) is not int or not 1 <= n <= 65536 or step == 0
                or not 0 <= range_min < range_max or type(yaw) not in (int, float)
                or not math.isfinite(yaw)):
            raise ValueError('invalid front scan geometry')
        angles = [angle_min + step * i + math.radians(yaw) for i in range(n)]
        self.bearings = [(math.cos(a), math.sin(a)) for a in angles]
        self.range = (max(range_min, profile.ranges[0]), min(range_max, profile.ranges[1]))
        self.decoder = struct.Struct(f'<{n}h')

    def decode(self, value):
        try:
            return self.decoder.unpack(base64.b64decode(value, validate=True))
        except (binascii.Error, struct.error, TypeError, ValueError):
            return None


def register_profile(scans, time_window, front_x, y_bands, mount, registration):
    """Build a profile from an explicitly selected stationary reference capture."""
    start, end = time_window
    first_geometry = None
    columns = None
    count = 0
    for stamp, geometry, encoded in scans:
        if stamp is None or not start <= stamp <= end or geometry is None:
            continue
        ranges = geometry.decode(encoded)
        if ranges is None:
            continue
        if first_geometry is None:
            first_geometry = geometry
            columns = [[] for _ in ranges]
        elif geometry is not first_geometry:
            raise ValueError('registration window crosses a change in scan geometry')
        for column, mm in zip(columns, ranges):
            if geometry.range[0] <= mm / 1000 <= geometry.range[1]:
                column.append(mm)
        count += 1
    if count < 3:
        raise ValueError('registration requires at least three stationary raw scans')
    bands = [[] for _ in y_bands]
    for (beam_x, beam_y), distances in zip(first_geometry.bearings, columns):
        if beam_x <= 0 or len(distances) <= count / 2:
            continue
        depth = median(distances) / 1000
        if sum(abs(mm / 1000 - depth) <= registration.get('tolerance_m', .025) for mm in distances) <= count / 2:
            continue
        x, y = mount[0] + depth * beam_x, mount[1] + depth * beam_y
        if not front_x[0] <= x <= front_x[1]:
            continue
        for band, (lo, hi) in zip(bands, y_bands):
            if lo <= y <= hi:
                band.append([x, y])
    return dict(**registration, bands=bands)


def main():
    import argparse
    from trajectory_evaluate import front_scans

    parser = argparse.ArgumentParser(description='Register a front profile from stationary raw LiDAR scans in start-body axes')
    parser.add_argument('capture', help='lidar_wall_capture JSONL or JSONL.gz')
    parser.add_argument('--stationary-host-s', type=float, nargs=2, required=True, metavar=('START', 'END'))
    parser.add_argument('--front-x-m', type=float, nargs=2, required=True, metavar=('MIN', 'MAX'))
    parser.add_argument('--band-y-m', type=float, nargs=2, action='append', required=True, metavar=('MIN', 'MAX'))
    parser.add_argument('--range-m', type=float, nargs=2, required=True, metavar=('MIN', 'MAX'))
    parser.add_argument('--along-bounds-m', type=float, nargs=2, required=True, metavar=('MIN', 'MAX'))
    parser.add_argument('--lidar-mount-xy', type=float, nargs=2, required=True, metavar=('X_M', 'Y_M'))
    parser.add_argument('--lidar-mount-yaw-deg', type=float, help='override capture metadata')
    parser.add_argument('--source', required=True, help='survey provenance and start-body registration description')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()

    try:
        window = pair(args.stationary_host_s)
        front_x = pair(args.front_x_m)
        bands = [pair(band) for band in args.band_y_m]
        if any(lo >= hi for lo, hi in [window, front_x, *bands]):
            raise ValueError('registration time and selection bounds must be increasing')
        mount = pair(args.lidar_mount_xy)
        registration = dict(version=1, source=args.source, range_m=args.range_m,
                            along_bounds_m=args.along_bounds_m)
        bounds = FrontProfile(args.source, pair(args.range_m), pair(args.along_bounds_m), (), .025, .07, 4)
        scans = front_scans(args.capture, bounds, args.lidar_mount_yaw_deg, 0.)
        profile = register_profile(scans, window, front_x, bands, mount, registration)
        FrontProfile.from_json(profile)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x') as stream:
            json.dump(profile, stream, indent=2, allow_nan=False)
            stream.write('\n')
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
