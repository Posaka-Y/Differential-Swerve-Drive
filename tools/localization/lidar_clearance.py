"""Group scan returns for clearance without extrapolating walls beyond their observed extent."""
from collections import deque
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from .scan_map import rotate


MIN_CLUSTER_POINTS = 5
MAX_BEAM_GAP_M = .035
MIN_WALL_LENGTH_M = .060
MAX_WALL_RESIDUAL_M = .012
MATCH_RADIUS_M = .045
HISTORY_S = .15
IMMEDIATE_MARGIN_M = .040


def point_segment_distances(points, start, end):
    delta = end - start
    fraction = np.clip((points - start) @ delta / max(float(delta @ delta), 1e-9), 0, 1)
    return np.linalg.norm(points - (start + fraction[:, None] * delta), axis=1)


def segment_distance(start, end, other_start, other_end):
    """Shortest distance between two finite segments, including point queries."""
    a = end - start
    b = other_end - other_start
    offset = other_start - start
    det = a[0] * b[1] - a[1] * b[0]
    if abs(det) > 1e-10:
        s = (offset[0] * b[1] - offset[1] * b[0]) / det
        t = (offset[0] * a[1] - offset[1] * a[0]) / det
        if 0 <= s <= 1 and 0 <= t <= 1:
            return 0.
    before = point_segment_distances(np.stack((other_start, other_end)), start, end)
    after = point_segment_distances(np.stack((start, end)), other_start, other_end)
    return float(min(before.min(), after.min()))


def wall_segment(points):
    center = points.mean(axis=0)
    shape = points - center
    _, _, axes = np.linalg.svd(shape, full_matrices=False)
    along = shape @ axes[0]
    if np.ptp(along) < MIN_WALL_LENGTH_M or np.std(shape @ axes[-1]) > MAX_WALL_RESIDUAL_M:
        return None
    return center + along.min() * axes[0], center + along.max() * axes[0]


@dataclass(frozen=True)
class ClearanceScan:
    points: np.ndarray
    confirmed: np.ndarray
    walls: tuple
    threshold: float

    def distances(self, target):
        """Return the confirmed and raw clearances for a path or a stationary turn."""
        origin = np.zeros(2)
        distances = point_segment_distances(self.points, origin, target)
        raw = float(distances.min())
        immediate = max(0., self.threshold - IMMEDIATE_MARGIN_M)
        keep = self.confirmed | (distances <= immediate)
        # Keep the result finite when all near returns are unconfirmed.
        clearance = float(distances[keep].min()) if keep.any() else max(raw, self.threshold)
        for start, end in self.walls:
            clearance = min(clearance, segment_distance(origin, target, start, end))
        return clearance, raw


class ClusteredClearance:
    def __init__(self, threshold):
        if not np.isfinite(threshold) or threshold <= IMMEDIATE_MARGIN_M:
            raise ValueError("Clearance must exceed the immediate-stop margin")
        self.threshold = threshold
        self.history = deque(maxlen=2)

    def reset(self):
        self.history.clear()

    def update(self, stamp, points, indices, odom_pose):
        """Use beam adjacency for geometry and the F405 frame for temporal matching."""
        world = rotate(points, odom_pose[2]) + odom_pose[:2]
        previous = [tree for time, tree in self.history if 0 < stamp - time <= HISTORY_S]
        confirmed = np.ones(len(points), dtype=bool)
        if previous:
            confirmed[:] = False
            for tree in previous:
                distances, _ = tree.query(world, distance_upper_bound=MATCH_RADIUS_M)
                confirmed |= distances <= MATCH_RADIUS_M
        self.history.append((stamp, cKDTree(world)))

        jumps = (np.diff(indices) != 1) | (np.linalg.norm(np.diff(points, axis=0), axis=1) > MAX_BEAM_GAP_M)
        walls = []
        for group in np.split(np.arange(len(points)), np.flatnonzero(jumps) + 1):
            if len(group) >= MIN_CLUSTER_POINTS:
                confirmed[group] = True
                wall = wall_segment(points[group])
                if wall is not None:
                    walls.append(wall)
        return ClearanceScan(points, confirmed, tuple(walls), self.threshold)
