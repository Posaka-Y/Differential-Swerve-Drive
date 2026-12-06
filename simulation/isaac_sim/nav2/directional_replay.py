"""Evaluate scan-supported AMCL translation corrections on a recorded ROS replay."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from calibrate_lidar import relative, rotation, surfaces


def wall_index(data):
    rows, cols = np.nonzero(data['grid'] == 100)
    centers = data['origin'] + (np.column_stack((cols, rows)) + .5)*data['resolution']
    return cKDTree(centers)


def wall_score(tree, points, pose):
    endpoints = points @ rotation(pose[2]).T + pose[:2]
    distance, _ = tree.query(endpoints)
    return float(np.median(distance))


def wall_heading(tree, ranges, pose, mount, *, fallback=True, join_fragments=False):
    """Fit long scan segments and compare their direction to nearby mapped faces."""
    angles = np.linspace(np.pi/2, -np.pi/2, len(ranges))
    indices = np.flatnonzero(np.isfinite(ranges) & (ranges >= .1) & (ranges <= 6.))
    if len(indices) < 20:
        return pose[2] if fallback else None
    points = ranges[indices,None]*np.column_stack((np.cos(angles[indices]), np.sin(angles[indices])))
    world = (points @ rotation(mount[2]).T + mount[:2]) @ rotation(pose[2]).T + pose[:2]
    distances, neighbors = tree.query(world, k=17)
    nearby = tree.data[neighbors]
    offsets = nearby-nearby.mean(axis=1, keepdims=True)
    values, axes = np.linalg.eigh(offsets.transpose(0,2,1) @ offsets)
    tangent = axes[:,:,1]
    good = (distances[:,0] < .12) & (values[:,0] < .02*values[:,1])
    cuts = ((np.diff(indices) > 3) | (np.linalg.norm(np.diff(points, axis=0),axis=1) > .12)
            | (abs(np.sum(tangent[1:]*tangent[:-1],axis=1)) < .98) | ~good[1:] | ~good[:-1])
    corrections, weights = [], []
    segments = np.split(np.arange(len(points)), np.flatnonzero(cuts)+1)
    if join_fragments:
        groups = []
        for ids in segments:
            if len(ids) < 4 or not good[ids].all():
                continue
            center = nearby[ids, 0].mean(axis=0)
            direction = tangent[ids[len(ids)//2]]
            for anchor, axis, pieces in groups:
                separation = center-anchor
                if (abs(direction @ axis) > .999 and
                        abs(separation[0]*axis[1]-separation[1]*axis[0]) < .015):
                    pieces.append(ids)
                    break
            else:
                groups.append((center, direction, [ids]))
        segments = [np.concatenate(pieces) for _, _, pieces in groups]
    for ids in segments:
        if len(ids) < 20:
            continue
        segment = world[ids]
        variance, basis = np.linalg.eigh(np.cov(segment.T))
        if variance[1] < .08 or variance[0] > .018**2:
            continue
        _, map_basis = np.linalg.eigh(tangent[ids].T @ tangent[ids])
        observed = np.arctan2(basis[1,1], basis[0,1])
        mapped = np.arctan2(map_basis[1,1], map_basis[0,1])
        delta = (mapped-observed+np.pi/2) % np.pi - np.pi/2
        if abs(delta) < np.deg2rad(2):
            corrections.append(delta)
            weights.append(variance[1]*len(ids))
    if not weights:
        return pose[2] if fallback else None
    return pose[2] + np.average(corrections, weights=weights)


def refine_translation(tree, centers, normals, pose, mount):
    world = (centers @ rotation(mount[2]).T + mount[:2]) @ rotation(pose[2]).T + pose[:2]
    distances, ids = tree.query(world, k=13)
    nearby = tree.data[ids]
    middle = nearby.mean(axis=1)
    centered = nearby-middle[:, None]
    values, axes = np.linalg.eigh(centered.transpose(0, 2, 1) @ centered)
    normal = axes[:, :, 0]
    observed = normals @ rotation(mount[2]+pose[2]).T
    good = ((distances[:, 0] < .06) & (values[:, 0] < .02*values[:, 1])
            & (abs(np.sum(normal*observed, axis=1)) > .94))
    normal = normal[good]
    if len(normal) < 8:
        return
    residual = np.sum(normal*(middle-world)[good], axis=1)
    # Downweight outliers and leave weakly observed directions to odometry.
    weights = np.minimum(1., .008/np.maximum(abs(residual), 1e-9))
    strength, axes = np.linalg.eigh(normal.T @ (weights[:, None]*normal))
    keep = strength > max(5., .08*strength.sum())
    basis = axes[:, keep]
    shift = basis @ ((basis.T @ (normal.T @ (weights*residual))) / strength[keep])
    if np.linalg.norm(shift) <= .05:
        pose[:2] += shift


def startup_rotation(tree, centers, normals, seed, odom, mount):
    """Fit one rotation about the start using signed wall distances and their lever arms."""
    body = centers @ rotation(mount[2]).T + mount[:2]
    arm = (body @ rotation(odom[2]).T + odom[:2]) @ rotation(seed[2]).T
    world = arm + seed[:2]
    distances, ids = tree.query(world, k=13)
    neighbors = tree.data[ids]
    middle = neighbors.mean(axis=1)
    centered = neighbors-middle[:, None]
    values, axes = np.linalg.eigh(centered.transpose(0, 2, 1) @ centered)
    normal = axes[:, :, 0]
    observed = normals @ rotation(seed[2]+odom[2]+mount[2]).T
    lever = normal[:, 1]*arm[:, 0]-normal[:, 0]*arm[:, 1]
    good = ((distances[:, 0] < .20) & (values[:, 0] < .02*values[:, 1])
            & (abs(np.sum(normal*observed, axis=1)) > .94) & (abs(lever) > 1.))
    if good.sum() < 8:
        return None
    candidates = np.sum(normal[good]*(middle-world)[good], axis=1)/lever[good]
    correction = np.median(candidates)
    if abs(correction) <= np.deg2rad(1.) and np.median(abs(candidates-correction)) <= np.deg2rad(.25):
        return correction
    return None


def constrain(data, result, verify_walls=False, align_heading=False, refine_walls=False, track_walls=False,
              heading_window_s=.5, trusted_seed=False, align_start=False, join_fragments=False):
    if align_start and not trusted_seed:
        raise ValueError("Aligning the start requires a trusted starting position")
    if trusted_seed and not (track_walls and align_heading):
        raise ValueError("Trusted seed requires wall tracking and heading alignment")
    if not np.isfinite(heading_window_s) or heading_window_s < 0:
        raise ValueError('Heading window must be finite and nonnegative')
    if not np.array_equal(data['t'], result['t']):
        raise ValueError("Scan and pose timestamps differ")
    previous = np.zeros(3)
    estimate = data['seed'].copy()
    laser_yaw = data['laser'][2]
    estimates, ranks, checks, observed_headings = [], [], [], []
    tree = wall_index(data) if verify_walls or align_heading or refine_walls or track_walls else None
    mount = data['laser']
    tracking = False
    heading_offsets = []
    start_alignment_pending = align_start
    for stamp, odom, ranges, enabled, amcl in zip(data['t'], data['odom'], data['ranges'], data['enabled'], result['amcl'], strict=True):
        motion = relative(previous, odom)
        estimate[:2] += rotation(estimate[2]) @ motion[:2]
        estimate[2] += motion[2]
        rank = 0
        checked = []
        heading_observed = False
        if enabled:
            centers, normals = surfaces(ranges)
            if len(normals) >= 6:
                eigenvalues, axes = np.linalg.eigh(normals.T @ normals / len(normals))
                # A single wall constrains its normal translation and heading.
                supported = eigenvalues > .08
                rank = int(supported.sum())
                basis = rotation(amcl[2]+laser_yaw) @ axes[:, supported]
                if not trusted_seed:
                    estimate[2] = amcl[2]
                # During local wall tracking, start from the propagated translation.
                # The map normals below determine which components the scan can update.
                for axis in ([] if track_walls and (tracking or trusted_seed) else basis.T):
                    correction = axis @ (amcl[:2]-estimate[:2])
                    candidate = estimate.copy()
                    candidate[:2] += axis*correction
                    # Only faces that constrain this translation can validate it.
                    if tracking and verify_walls and abs(correction) > 2*data['resolution']:
                        projected = normals @ (rotation(amcl[2]+laser_yaw).T @ axis)
                        selected = abs(projected) > .7
                        if np.count_nonzero(selected) >= 6:
                            body = centers[selected] @ rotation(mount[2]).T + mount[:2]
                            before = wall_score(tree, body, estimate)
                            after = wall_score(tree, body, candidate)
                            checked.append([float(correction), before, after])
                            if after > before + data['resolution']:
                                continue
                    estimate = candidate
                if align_heading:
                    candidate = estimate.copy()
                    delta = None
                    if start_alignment_pending:
                        delta = startup_rotation(tree, centers, normals, data['seed'], odom, mount)
                        if delta is not None:
                            candidate[:2] = data['seed'][:2] + rotation(data['seed'][2]+delta) @ odom[:2]
                            candidate[2] = data['seed'][2]+odom[2]+delta
                    heading = wall_heading(tree, ranges, candidate, mount, fallback=False,
                                           join_fragments=join_fragments)
                    heading_observed = heading is not None
                    if heading is None:
                        heading = estimate[2]
                    elif start_alignment_pending:
                        if delta is not None:
                            estimate[:2] = candidate[:2]
                        start_alignment_pending = False
                    offset = np.arctan2(np.sin(heading-odom[2]), np.cos(heading-odom[2]))
                    heading_offsets = [(t, a) for t, a in heading_offsets if stamp-t <= heading_window_s+1e-8]
                    heading_offsets.append((stamp, offset))
                    offsets = np.unwrap([a for _, a in heading_offsets])
                    estimate[2] = odom[2] + np.median(offsets)
                if refine_walls or track_walls:
                    refine_translation(tree, centers, normals, estimate, mount)
                tracking = True
        estimates.append(estimate.copy().tolist())
        ranks.append(rank)
        checks.append(checked)
        observed_headings.append(heading_observed)
        previous = odom
    return dict(t=result['t'], amcl=estimates, supported_axes=ranks, wall_checks=checks, heading_observed=observed_headings)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('scans', 'replay', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--verify-walls', action='store_true')
    parser.add_argument('--align-heading', action='store_true')
    parser.add_argument('--refine-walls', action='store_true')
    parser.add_argument('--track-walls', action='store_true',
                        help='After acquisition, refine propagated translation along matched wall normals')
    parser.add_argument('--heading-window-s', type=float, default=.5,
                        help='History of measured heading offsets used by --align-heading, seconds')
    parser.add_argument('--trusted-seed', action='store_true',
                        help='Start wall tracking at a known pose; use propagated heading as the wall-fit prior')
    parser.add_argument('--align-start', action='store_true',
                        help='Rotate displacement from the trusted start at the first matched wall heading')
    parser.add_argument('--initial-pose', type=float, nargs=3, metavar=('X_M','Y_M','YAW_RAD'),
                        help='Use an externally estimated initial pose with --trusted-seed')
    parser.add_argument('--join-wall-fragments', action='store_true',
                        help='Pool observed fragments matching the same mapped wall line for heading')
    args = parser.parse_args()
    if args.initial_pose is not None and (not args.trusted_seed or not np.isfinite(args.initial_pose).all()):
        parser.error('--initial-pose requires --trusted-seed and finite coordinates')
    with np.load(args.scans) as data:
        prepared = dict(data, seed=np.asarray(args.initial_pose)) if args.initial_pose is not None else data
        result = constrain(prepared, json.loads(args.replay.read_text()), args.verify_walls, args.align_heading, args.refine_walls, args.track_walls, args.heading_window_s, args.trusted_seed, args.align_start, args.join_wall_fragments)
    args.output.write_text(json.dumps(result, allow_nan=False)+'\n')
