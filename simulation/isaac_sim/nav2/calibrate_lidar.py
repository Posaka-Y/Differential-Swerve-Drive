"""Estimate planar base->laser from paired F405 poses and 180-degree corridor scans."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial import cKDTree


def rotation(angle):
    c, s = np.cos(angle), np.sin(angle)
    return np.array([[c, -s], [s, c]])


def relative(a, b):
    return np.r_[rotation(-a[2]) @ (b[:2] - a[:2]), math.remainder(b[2] - a[2], math.tau)]


def laser_motion(body, mount):
    translation = body[:2] + (rotation(body[2]) - np.eye(2)) @ mount[:2]
    return np.r_[rotation(-mount[2]) @ translation, body[2]]


def surfaces(ranges):
    # Estimate wall normals from a local line fit. Reject gaps and small clusters.
    bearings = np.linspace(np.pi/2, -np.pi/2, len(ranges))
    valid = np.isfinite(ranges) & (ranges >= .1) & (ranges <= 6.)
    points = np.column_stack((np.cos(bearings), np.sin(bearings))) * np.where(valid, ranges, 0.)[:, None]
    centers, normals = [], []
    for i in range(5, len(ranges)-5, 3):
        window = slice(i-5, i+6)
        if not valid[window].all() or np.ptp(ranges[window]) > .35:
            continue
        samples = points[window]
        center = samples.mean(axis=0)
        values, axes = np.linalg.eigh(np.cov((samples-center).T))
        if values[1] > .024**2 and values[0] < min(.016**2, .12*values[1]):
            centers.append(center)
            normals.append(axes[:, 0])
    return np.asarray(centers), np.asarray(normals)


def scan_motion(reference, moving, guess):
    target, normals = reference
    points, directions = moving
    if min(len(points), len(target)) < 20:
        return None
    tree = cKDTree(target)
    pose = guess.copy()
    for _ in range(18):
        rotated = points @ rotation(pose[2]).T
        transformed = rotated + pose[:2]
        distance, ids = tree.query(transformed)
        n = normals[ids]
        parallel = np.sum((directions @ rotation(pose[2]).T)*n, axis=1)
        residual = np.sum((transformed-target[ids])*n, axis=1)
        keep = (distance < .16) & (abs(parallel) > .9) & (abs(residual) < .055)
        if keep.sum() < 18:
            return None
        jac = np.column_stack((n, rotated[:, 0]*n[:, 1]-rotated[:, 1]*n[:, 0]))[keep]
        weights = np.minimum(1., .01 / np.maximum(abs(residual[keep]), 1e-9))**.5
        step, _, _, singular = np.linalg.lstsq(jac*weights[:, None], -residual[keep]*weights, rcond=None)
        if singular[-1] < .08*singular[0]:
            return None
        pose += step
        if np.linalg.norm(step) < 1e-5:
            break
    return pose


def calibrate(data, initial):
    poses, times = data['odom'], data['t']
    scans = [surfaces(r) if enabled else None for r, enabled in zip(data['ranges'], data['enabled'])]
    pairs = []
    for i in range(0, len(times), 4):
        j = np.searchsorted(times, times[i]+1.2-1e-6)
        if j >= len(times) or scans[i] is None or scans[j] is None:
            continue
        a = relative(poses[i], poses[j])
        b = scan_motion(scans[i], scans[j], laser_motion(a, initial))
        if b is not None:
            pairs.append((a, b))

    def residual(mount):
        return np.concatenate([laser_motion(a, mount)[:2]-b[:2] for a, b in pairs])

    if len(pairs) < 3:
        raise ValueError("Too few usable scan pairs")
    fit = least_squares(residual, initial, loss='soft_l1', f_scale=.005)
    singular = np.linalg.svd(fit.jac, compute_uv=False)
    if not fit.success or singular[-1] < .02 * singular[0] or singular[-1] < .1:
        raise ValueError("Insufficient independent translation and rotation for mount calibration")
    return dict(laser=fit.x.tolist(), pairs=len(pairs), residual_median_mm=float(
        np.median(np.linalg.norm(residual(fit.x).reshape(-1, 2), axis=1))*1000))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--initial', nargs=3, type=float, required=True, metavar=('X_M','Y_M','YAW_DEG'))
    args = parser.parse_args()
    initial = np.array(args.initial)
    initial[2] = np.deg2rad(initial[2])
    with np.load(args.input) as data:
        result = calibrate(data, initial)
    args.output.write_text(json.dumps(result, indent=2)+'\n')
    print(result)
