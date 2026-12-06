"""Locate candidate floor balls in the horizontal plane of a single range scan."""
from dataclasses import dataclass, replace
import math

import numpy as np

from .core import Scan


@dataclass(frozen=True)
class BallCandidate:
    center: tuple[float, float]
    first_beam: int
    last_beam: int


def without_ball_returns(scan, candidates):
    ranges = scan.ranges.copy()
    for candidate in candidates:
        ranges[candidate.first_beam:candidate.last_beam + 1] = np.inf
    return replace(scan, ranges=ranges)


def detect_balls(scan: Scan, scan_height_m: float, diameter_m: float):
    """Return candidate centers in laser-frame meters, in acquisition order."""
    radius = diameter_m / 2
    if not math.isfinite(radius) or radius <= 0 or not math.isfinite(scan_height_m):
        raise ValueError("Expected a finite scan height and positive ball diameter")
    if not 0 < scan_height_m < diameter_m:
        return []
    section = math.sqrt(scan_height_m * (diameter_m - scan_height_m))
    values = scan.ranges
    valid = np.flatnonzero(np.isfinite(values) & (values >= scan.range_min) & (values <= scan.range_max))
    gaps = (np.diff(valid) > 1) | (np.abs(np.diff(values[valid])) > diameter_m)
    candidates = []
    for cluster in np.split(valid, np.flatnonzero(gaps) + 1):
        if len(cluster) < 3:
            continue
        ranges = values[cluster]
        angles = scan.angle_min + scan.angle_increment * cluster
        bearing = (angles[0] + angles[-1]) / 2
        delta = angles - bearing
        # Invert the front circle intersection for each return at this bearing.
        lateral = ranges * np.sin(delta)
        if np.max(np.abs(lateral)) > section + .003:
            continue
        distances = ranges * np.cos(delta) + np.sqrt(np.maximum(0., section**2 - lateral**2))
        distance = float(np.median(distances))
        # Both silhouette edges should fall within about one beam of the cluster.
        half_width = math.asin(min(1., section / max(distance, section)))
        if abs(half_width - abs(delta[0])) > abs(scan.angle_increment) + .002:
            continue
        if np.sqrt(np.mean((distances - distance)**2)) <= .016:
            center = (distance * math.cos(bearing), distance * math.sin(bearing))
            candidates.append(BallCandidate(center, int(cluster[0]), int(cluster[-1])))
    return candidates
