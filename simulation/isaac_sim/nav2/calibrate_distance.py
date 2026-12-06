"""Estimate F405 distance gain from a common endpoint wall or a surveyed final wall."""
import argparse
import json
from pathlib import Path

import numpy as np

from calibrate_lidar import rotation


def wall_at_stop(ranges, odom, mount):
    angles = np.linspace(np.pi/2, -np.pi/2, len(ranges))
    center_beams = ranges[(abs(angles) < np.deg2rad(3)) & np.isfinite(ranges)]
    if not len(center_beams):
        raise ValueError("No forward wall return")
    aperture = np.clip(np.arctan2(.35, np.median(center_beams)), np.deg2rad(12), np.deg2rad(30))
    mask = (abs(angles) < aperture) & np.isfinite(ranges) & (ranges >= .1) & (ranges <= 6.)
    if mask.sum() < 50:
        raise ValueError("Insufficient forward wall coverage")
    rays = np.column_stack((np.cos(angles[mask]), np.sin(angles[mask])))
    points = (rays*ranges[mask, None]) @ rotation(mount[2]).T + mount[:2]
    points = points @ rotation(odom[2]).T
    center = points.mean(axis=0)
    eigenvalues, axes = np.linalg.eigh(np.cov((points-center).T))
    normal = axes[:, 0]
    if eigenvalues[0] > .02**2 or eigenvalues[1] < .1**2:
        raise ValueError("Forward returns do not describe a sufficiently broad planar wall")
    if center @ normal < 0:
        normal = -normal
    return center, normal


def distance_gain(data):
    idx = np.flatnonzero(data['enabled'])
    if len(idx) < 4:
        raise ValueError("Expected endpoint scans")
    i, j = idx[[0,-1]]
    odom = data['odom']
    for a, b in (idx[:2], idx[-2:]):
        delta = odom[b]-odom[a]
        if np.linalg.norm(delta[:2]) > .002 or abs(np.arctan2(np.sin(delta[2]), np.cos(delta[2]))) > .01:
            raise ValueError("Endpoint scans must be recorded at rest")
    start, n1 = wall_at_stop(data['ranges'][i], odom[i], data['laser'])
    end, n2 = wall_at_stop(data['ranges'][j], odom[j], data['laser'])
    if n1 @ n2 < np.cos(np.deg2rad(3)):
        raise ValueError("Inconsistent endpoint wall normals")
    normal = (n1+n2)/np.linalg.norm(n1+n2)
    displacement = odom[j,:2]-odom[i,:2]
    baseline = displacement @ normal
    if abs(baseline) < 1. or abs(baseline) < .95*np.linalg.norm(displacement):
        raise ValueError("Insufficient travel along the wall normal")
    gain = float(((start-end) @ normal)/baseline)
    if gain <= 0 or not np.isfinite(gain):
        raise ValueError("Invalid distance gain")
    return gain


def surveyed_wall_gain(data, wall, sector_deg):
    """Use the final enabled deskewed scan and a wall-only sector in laser coordinates."""
    normal_deg, offset = wall
    low, high = sector_deg
    if not np.isfinite([*wall, low, high]).all() or low >= high:
        raise ValueError('Expected finite wall parameters and an increasing bearing sector')
    enabled = np.flatnonzero(data['enabled'])
    if not len(enabled):
        raise ValueError('No enabled endpoint scan')
    idx = enabled[-1]
    seed, mount, rel = data['seed'], data['laser'], data['odom'][idx]
    gain = float(data.get('f405_distance_gain', 1.))
    if not np.isfinite([*seed, *mount, *rel, gain]).all() or gain <= 0:
        raise ValueError('Invalid capture geometry or input distance gain')
    normal = rotation(np.deg2rad(normal_deg))[:, 0]
    baseline = normal @ (rotation(seed[2]) @ rel[:2])
    if abs(baseline) < 1.:
        raise ValueError('Need at least one metre of displacement along the surveyed normal')

    angles = data['angles']
    ranges = data['ranges'][idx]
    valid = ((angles >= np.deg2rad(low)) & (angles <= np.deg2rad(high)) &
             np.isfinite(ranges) & (ranges > 0))
    if valid.sum() < 12:
        raise ValueError('Need at least twelve endpoint returns in the surveyed wall sector')
    rays = np.column_stack((np.cos(angles[valid]), np.sin(angles[valid])))
    body_points = (rays*ranges[valid, None]) @ rotation(mount[2]).T + mount[:2]
    projected = body_points @ rotation(seed[2]+rel[2]).T @ normal
    projections = offset - normal @ seed[:2] - projected
    measured = float(np.median(projections))
    absolute_gain = gain * measured / baseline
    if not np.isfinite(absolute_gain) or absolute_gain <= 0:
        raise ValueError('Surveyed wall and captured displacement imply an invalid gain')
    return dict(distance_gain=absolute_gain, input_gain=gain, scan_index=int(idx),
                beams=int(valid.sum()), odom_normal_m=float(baseline), surveyed_normal_m=measured,
                wall_residual_mad_mm=float(np.median(abs(projections-measured))*1000))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--surveyed-wall', type=float, nargs=2, metavar=('NORMAL_DEG','OFFSET_M'),
                        help='Map-frame plane n dot position = offset, normal CCW from map +X')
    parser.add_argument('--wall-sector-deg', type=float, nargs=2, metavar=('LOW','HIGH'),
                        help='Deskewed laser bearings occupied by the measured face in the final enabled scan')
    args = parser.parse_args()
    if (args.surveyed_wall is None) != (args.wall_sector_deg is None):
        parser.error('Supply --surveyed-wall and --wall-sector-deg together')
    with np.load(args.input) as data:
        result = (surveyed_wall_gain(data,args.surveyed_wall,args.wall_sector_deg)
                  if args.surveyed_wall else dict(distance_gain=distance_gain(data)))
    print(json.dumps(result,allow_nan=False))
