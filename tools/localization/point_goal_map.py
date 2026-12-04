"""Check a short straight segment against a ROS trinary occupancy map."""

import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt
import yaml

from .point_goal import MAX_DISTANCE_M


class GoalMap:
    def __init__(self, path):
        metadata = yaml.safe_load(path.read_text(encoding="utf-8"))
        x, y, yaw = metadata["origin"]
        self.resolution = float(metadata["resolution"])
        self.origin = np.array((x, y))
        self.yaw = yaw
        if (metadata.get("mode", "trinary") != "trinary"
                or not all(map(math.isfinite, (x, y, yaw, self.resolution)))
                or self.resolution <= 0
                or not 0 <= metadata["free_thresh"] < metadata["occupied_thresh"] <= 1):
            raise ValueError("Expected a metric trinary occupancy map")
        with Image.open(path.parent / metadata["image"]) as image:
            values = np.asarray(image.convert("L"))[::-1] / 255.0
        occupancy = values if metadata["negate"] else 1.0 - values
        free = occupancy < metadata["free_thresh"]
        padded = np.pad(free, 1)
        self.distance = distance_transform_edt(padded)[1:-1, 1:-1] * self.resolution

    def segment_clearance(self, start, goal, *, distance_limit=MAX_DISTANCE_M):
        """Conservative lower bound on distance to occupied or unknown space."""
        length = math.dist(start, goal)
        if not math.isfinite(length) or length > distance_limit:
            return 0.0
        intervals = max(1, math.ceil(2 * length / self.resolution))
        points = np.linspace(start, goal, intervals + 1) - self.origin
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        col, row = np.floor(points @ ((c, -s), (s, c)) / self.resolution).astype(int).T
        height, width = self.distance.shape
        if np.any((col < 0) | (col >= width) | (row < 0) | (row >= height)):
            return 0.0
        # Allow for the sample and obstacle positions within their cells, and
        # for the maximum distance between the continuous segment and a sample.
        padding = math.sqrt(2) * self.resolution + length / (2 * intervals)
        return max(0.0, float(self.distance[row, col].min()) - padding)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map", type=Path, required=True)
    parser.add_argument("--start", nargs=2, type=float, required=True, metavar=("X", "Y"))
    parser.add_argument("--goal", nargs=2, type=float, required=True, metavar=("X", "Y"))
    parser.add_argument("--clearance-m", type=float, required=True,
                        help="measured footprint radius plus clearance allowance")
    args = parser.parse_args()
    distance = math.dist(args.start, args.goal)
    if not math.isfinite(distance) or not math.isfinite(args.clearance_m) or args.clearance_m <= 0:
        parser.error("coordinates and positive clearance must be finite")
    clearance = GoalMap(args.map).segment_clearance(args.start, args.goal)
    clear = clearance >= args.clearance_m
    print(json.dumps(dict(start_m=args.start, goal_m=args.goal, distance_m=distance,
                          clearance_lower_bound_m=clearance, required_clearance_m=args.clearance_m,
                          route_clear=clear)))
    return 0 if clear else 1


if __name__ == "__main__":
    raise SystemExit(main())
