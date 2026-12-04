"""Fit two surveyed faces and infer the base pose from their common corner."""
import math

import numpy as np

from .scan_map import rotate


class HomeLandmark:
    def __init__(self, corner, heading, lengths):
        self.corner = np.asarray(corner, dtype=float)
        if self.corner.shape != (2,) or not np.isfinite(self.corner).all():
            raise ValueError("Invalid home corner")
        self.headings = (math.radians(heading), math.radians(heading) + math.pi / 2)
        self.lengths = tuple(lengths)
        if not math.isfinite(heading) or len(self.lengths) != 2 or not all(
                .25 <= length <= 1.5 for length in self.lengths):
            raise ValueError("Invalid home faces")

    def match(self, points, prediction):
        local = rotate(points, prediction[2]) + prediction[:2] - self.corner
        normals, offsets, yaw_errors = [], [], []
        for heading, length in zip(self.headings, self.lengths):
            direction = np.array([math.cos(heading), math.sin(heading)])
            normal = np.array([-direction[1], direction[0]])
            along = local @ direction
            across = local @ normal
            face = local[(along > .07) & (along < length) & (abs(across) < .075)]
            if len(face) < 15:
                return None
            center = face.mean(axis=0)
            _, _, axes = np.linalg.svd(face - center, full_matrices=False)
            tangent = axes[0]
            if tangent @ direction < 0:
                tangent = -tangent
            normal = np.array([-tangent[1], tangent[0]])
            if np.ptp(face @ tangent) < .15 or np.std(face @ normal) > .012:
                return None
            normals.append(normal)
            offsets.append(center @ normal)
            yaw_errors.append(math.remainder(heading - math.atan2(tangent[1], tangent[0]), math.tau))
        if max(map(abs, yaw_errors)) > math.radians(6) or abs(yaw_errors[0] - yaw_errors[1]) > math.radians(4):
            return None
        corner_offset = np.linalg.solve(normals, offsets)
        yaw_delta = sum(yaw_errors) / 2
        position = self.corner + rotate(prediction[:2] - self.corner - corner_offset, yaw_delta)
        if np.linalg.norm(position - prediction[:2]) > .085:
            return None
        return np.r_[position, prediction[2] + yaw_delta]
