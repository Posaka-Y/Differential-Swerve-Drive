"""Score stationary LaserScan returns on a surveyed, unobstructed planar wall sector."""
import argparse
import base64
import json
from itertools import groupby
from pathlib import Path

import numpy as np


def recorded_scans(path):
    from rclpy.serialization import deserialize_message
    from sensor_msgs.msg import LaserScan

    with path.open() as stream:
        for line in stream:
            row = json.loads(line)
            scan = deserialize_message(base64.b64decode(row['cdr_b64'], validate=True), LaserScan)
            stamp = scan.header.stamp.sec * 10**9 + scan.header.stamp.nanosec
            if stamp != row['header_ns']:
                raise ValueError('Capture timestamp differs from the LaserScan header')
            yield stamp, scan


def measure(scans, distance_m, normal_deg, sector_deg, incidence_edges_deg=(), range_edges_m=(), *, calibration=None):
    low, high = sector_deg
    if not np.all(np.isfinite([distance_m, normal_deg, low, high])) or distance_m <= 0 or low >= high:
        raise ValueError('Expected a positive perpendicular distance and an increasing angular sector')
    edges = np.asarray(incidence_edges_deg, dtype=float)
    if edges.ndim != 1 or not np.all(np.isfinite(edges)) or np.any(np.diff(np.r_[0., edges, 90.]) <= 0):
        raise ValueError('Incidence boundaries must increase strictly between 0 and 90 degrees')
    range_edges = np.asarray(range_edges_m, dtype=float)
    if (range_edges.ndim != 1 or not np.isfinite(range_edges).all()
            or np.any(np.diff(np.r_[0., range_edges]) <= 0)):
        raise ValueError('Range boundaries must be finite, positive and strictly increasing')
    bins = []
    errors = []
    geometry = None
    stamps = []
    missing = total = all_missing = run = max_run = 0
    for stamp, scan in scans:
        if stamps and stamp <= stamps[-1]:
            raise ValueError('Expected increasing scan timestamps')
        stamps.append(stamp)
        ranges = np.asarray(scan.ranges, dtype=float)
        current = (scan.header.frame_id, len(ranges), scan.angle_min, scan.angle_increment,
                   scan.range_min, scan.range_max)
        if geometry is None:
            geometry = current
            angles = scan.angle_min + scan.angle_increment * np.arange(len(ranges))
            sector = (angles >= np.deg2rad(low)) & (angles <= np.deg2rad(high))
            cosine = np.cos(angles[sector] - np.deg2rad(normal_deg))
            if not sector.any() or np.any(cosine <= 0) or not np.isfinite(angles).all() or scan.angle_increment == 0:
                raise ValueError('Selected beams must intersect the forward side of the measured plane')
            expected = distance_m / cosine
            if not np.all((expected >= scan.range_min) & (expected <= scan.range_max)):
                raise ValueError('Expected wall returns exceed the recorded sensor limits')
            if edges.size or range_edges.size:
                incidence = np.rad2deg(np.arccos(np.clip(cosine, 0., 1.)))
                indices = np.searchsorted(edges, incidence, side='right')
                for index, (low_angle, high_angle) in enumerate(zip(np.r_[0., edges], np.r_[edges, 90.])):
                    mask = indices == index
                    if edges.size:
                        bins.append((mask, low_angle, high_angle, None, None, [], None))
                    if range_edges.size:
                        range_index = np.searchsorted(range_edges, expected, side='right')
                        for k, lower in enumerate(np.r_[0., range_edges]):
                            upper = float(range_edges[k]) if k < len(range_edges) else None
                            bins.append((mask & (range_index == k), low_angle, high_angle,
                                         float(lower), upper, [], []))
        elif current != geometry:
            raise ValueError('Scan frame or geometry changed during the stationary capture')
        selected = ranges[sector]
        valid = np.isfinite(selected) & (selected >= scan.range_min) & (selected <= scan.range_max)
        if calibration is not None:
            selected = calibration.apply(selected)
        total += len(selected)
        missing += int((~valid).sum())
        for mask, _, _, _, _, residuals, empty_scans in bins:
            selected_bin = valid & mask
            if empty_scans is not None:
                empty_scans.append(not selected_bin.any())
            residuals.extend((selected[selected_bin] - expected[selected_bin]) * 1000)
        if valid.any():
            run = 0
            errors.extend((selected[valid] - expected[valid]) * 1000)
        else:
            all_missing += 1
            run += 1
            max_run = max(max_run, run)
    if not stamps:
        raise ValueError('Empty scan capture')
    result = dict(scans=len(stamps), beams=total, missing_fraction=missing/total,
                scans_without_returns=all_missing, longest_empty_run_scans=max_run,
                max_inter_scan_s=float(max(np.diff(stamps))*1e-9) if len(stamps)>1 else None,
                radial_bias_mm=float(np.mean(errors)) if errors else None,
                radial_std_mm=float(np.std(errors)) if errors else None,
                radial_abs_p95_mm=float(np.percentile(np.abs(errors),95)) if errors else None)

    if bins:
        for mask, low_angle, high_angle, lower, upper, residuals, empty_scans in bins:
            count = len(stamps) * int(mask.sum())
            cell = dict(
                min_deg=float(low_angle), max_deg=float(high_angle), beams=count, returns=len(residuals),
                missing_fraction=1-len(residuals)/count if count else None,
                radial_bias_mm=float(np.mean(residuals)) if residuals else None,
                radial_std_mm=float(np.std(residuals)) if residuals else None)
            if lower is None:
                result.setdefault('incidence_bins', []).append(cell)
            else:
                longest = max((sum(group) for empty, group in groupby(empty_scans) if empty), default=0)
                cell.update(min_range_m=lower, max_range_m=upper,
                            scans_without_returns=sum(empty_scans) if count else None,
                            longest_empty_run_scans=longest if count else None)
                result.setdefault('range_incidence_bins', []).append(cell)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scans_jsonl', type=Path)
    parser.add_argument('--distance-m', required=True, type=float, help='Measured perpendicular distance from LiDAR origin to wall')
    parser.add_argument('--normal-deg', required=True, type=float, help='Bearing of the closest point on the wall in LaserScan coordinates')
    parser.add_argument('--sector-deg', nargs=2, required=True, type=float, metavar=('LOW','HIGH'),
                        help='Recorded bearings covered only by the target timber face')
    parser.add_argument('--incidence-edges-deg', nargs='+', type=float,
                        help='Also report return loss and radial error by absolute angle from the wall normal')
    parser.add_argument('--range-edges-m', nargs='+', type=float,
                        help='Also group beams by surveyed slant range within each incidence bin')
    args = parser.parse_args()
    print(json.dumps(measure(recorded_scans(args.scans_jsonl), args.distance_m, args.normal_deg, args.sector_deg, args.incidence_edges_deg or (), args.range_edges_m or ()), indent=2, allow_nan=False))
