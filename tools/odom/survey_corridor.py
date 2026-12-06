"""Measure opposing walls from stationary scans and an externally surveyed chassis pose."""
import argparse
import json
from pathlib import Path

import numpy as np


def survey(angles, ranges, jig, mount, normal_deg, wall_offsets, gate_m, incidence_deg):
    angles, ranges = np.asarray(angles, dtype=float), np.asarray(ranges, dtype=float)
    if (angles.ndim != 1 or ranges.ndim != 2 or ranges.shape[1] != angles.size or
            not np.isfinite(angles).all() or not np.isfinite([*jig, *mount, *wall_offsets,
                                                             normal_deg, gate_m, incidence_deg]).all()):
        raise ValueError('Invalid scan geometry or survey coordinates')
    low, high = wall_offsets
    if not 0 < incidence_deg < 90 or not 0 < 2*gate_m < high-low:
        raise ValueError('Expected distinct wall gates and incidence between 0 and 90 degrees')
    yaw = np.deg2rad(jig[2])
    c, s = np.cos(yaw), np.sin(yaw)
    origin = np.array(jig[:2]) + np.array([[c, -s], [s, c]]) @ mount[:2]
    normal = np.array([np.cos(np.deg2rad(normal_deg)), np.sin(np.deg2rad(normal_deg))])
    origin_offset = float(origin @ normal)
    if not low < origin_offset < high:
        raise ValueError('Laser origin must be between the selected walls')
    projection = np.cos(angles + yaw + np.deg2rad(mount[2] - normal_deg))
    limit = np.cos(np.deg2rad(incidence_deg))
    offsets = []
    for scan in ranges:
        valid = np.isfinite(scan) & (scan > 0)
        distance = origin_offset + np.where(valid, scan, 0.) * projection
        neg = distance[valid & (projection <= -limit) & (abs(distance-low) <= gate_m)]
        pos = distance[valid & (projection >= limit) & (abs(distance-high) <= gate_m)]
        if min(len(neg), len(pos)) >= 12:
            offsets.append((np.median(neg), np.median(pos)))
    if len(offsets) < 5:
        raise ValueError('Need at least five scans with twelve accepted returns on each wall')
    offsets = np.array(offsets)
    centers = offsets.mean(axis=1)
    widths = offsets[:, 1] - offsets[:, 0]
    return dict(laser_map_xy_m=origin.tolist(), normal_deg=normal_deg, scans=len(ranges),
                paired_scans=len(offsets), low_offset_m=float(np.median(offsets[:, 0])),
                high_offset_m=float(np.median(offsets[:, 1])), center_offset_m=float(np.median(centers)),
                width_m=float(np.median(widths)),
                center_mad_mm=float(1000*np.median(abs(centers-np.median(centers)))))


if __name__ == '__main__':
    from range_calibration import RangeCalibration

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stationary_npz', type=Path)
    parser.add_argument('--jig', type=float, nargs=3, required=True, metavar=('MAP_X_M','MAP_Y_M','YAW_DEG'))
    parser.add_argument('--mount', type=float, nargs=3, required=True, metavar=('BODY_X_M','BODY_Y_M','YAW_DEG'))
    parser.add_argument('--normal-deg', type=float, required=True)
    parser.add_argument('--wall-offsets-m', type=float, nargs=2, required=True, metavar=('LOW','HIGH'))
    parser.add_argument('--gate-m', type=float, default=.12)
    parser.add_argument('--max-incidence-deg', type=float, default=12.)
    parser.add_argument('--range-calibration', type=Path)
    args = parser.parse_args()
    calibration = RangeCalibration.load(args.range_calibration) if args.range_calibration else RangeCalibration()
    try:
        with np.load(args.stationary_npz) as data:
            raw = data['ranges']
            ranges = np.where(np.isfinite(raw) & (raw > 0), calibration.apply(raw), np.inf)
            report = survey(data['angles'], ranges, args.jig, args.mount, args.normal_deg,
                            args.wall_offsets_m, args.gate_m, args.max_incidence_deg)
    except (ValueError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(dict(**report, **calibration.metadata()), allow_nan=False))
