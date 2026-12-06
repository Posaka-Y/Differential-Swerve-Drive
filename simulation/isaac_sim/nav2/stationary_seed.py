"""Refine a coarse starting pose using a stationary stack of scans in the replay format."""
import argparse
import json
from pathlib import Path

import numpy as np

from directional_replay import rotation, wall_index


def fit(data, scans, prior):
    tree = wall_index(data)
    ranges = np.median(scans, axis=0)
    angles = np.linspace(np.pi/2, -np.pi/2, len(ranges))
    good = np.isfinite(ranges) & (ranges >= .1) & (ranges <= data.get('range_max', 6.))
    points = np.column_stack((np.cos(angles[good]), np.sin(angles[good])))*ranges[good, None]
    laser = data['laser']
    body = points @ rotation(laser[2]).T + laser[:2]
    pose = np.array(prior, dtype=float)
    rank = 0
    for _ in range(6):
        arm = body @ rotation(pose[2]).T
        world = arm + pose[:2]
        distances, ids = tree.query(world, k=13)
        neighbors = tree.data[ids]
        middle = neighbors.mean(axis=1)
        centered = neighbors-middle[:, None]
        eigen, axes = np.linalg.eigh(centered.transpose(0, 2, 1) @ centered)
        near = (distances[:, 0] < .08) & (eigen[:, 0] < .02*eigen[:, 1])
        if near.sum() < 15:
            break
        normal = axes[near, :, 0]
        lever = normal[:, 1]*arm[near, 0]-normal[:, 0]*arm[near, 1]
        design = np.column_stack((normal, lever))
        residual = np.sum(normal*(middle-world)[near], axis=1)
        step, _, rank, _ = np.linalg.lstsq(design, residual, rcond=.04)
        pose += step
        if np.linalg.norm(step) < 1e-7:
            break
    return pose, int(rank)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stationary_scans', type=Path)
    parser.add_argument('--prior', nargs=3, type=float, required=True, metavar=('X_M','Y_M','YAW_RAD'))
    args = parser.parse_args()
    with np.load(args.stationary_scans) as data:
        pose, rank = fit(data, data['ranges'], args.prior)
    print(json.dumps(dict(seed=pose.tolist(), observable_dimensions=rank)))
