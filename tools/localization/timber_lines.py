"""Bounded line matching for the west-facing LiDAR at the third trench."""

from dataclasses import dataclass
from collections.abc import Iterable
import math

import numpy as np

from .core import Match, Pose, rotate


@dataclass(frozen=True)
class TimberSegment:
    """Finite map face in metres, with an outward unit normal.

    A front face observes map X. A side face observes map Y.
    """

    id: str
    start: tuple[float, float]
    end: tuple[float, float]
    normal: tuple[float, float]
    axis: str


@dataclass(frozen=True)
class TimberMatch(Match):
    mode: str = "none"
    constrained: tuple[bool, bool, bool] = (False, False, False)
    segments: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Line:
    points: np.ndarray
    center: np.ndarray
    direction: np.ndarray
    length: float


@dataclass(frozen=True)
class _Association:
    line: _Line
    face: TimberSegment
    angle: float
    shift: float


class TimberLineMatcher:
    """Match scan-ordered base points, as supplied by Localizer.match_scan."""

    def __init__(self, segments: Iterable[TimberSegment], *, cluster_distance_m=.030, min_points=8,
                 min_length_m=.15, max_rms_m=.015, inlier_distance_m=.045,
                 normal_tolerance_rad=math.radians(10), max_translation_m=.22,
                 max_yaw_rad=math.radians(10)):
        thresholds = (cluster_distance_m, min_length_m, max_rms_m, inlier_distance_m,
                      normal_tolerance_rad, max_translation_m, max_yaw_rad)
        if not all(math.isfinite(v) and v > 0 for v in thresholds) or min_points < 2:
            raise ValueError("Expected positive line matching thresholds")
        self.cluster_distance_m = cluster_distance_m
        self.min_points = min_points
        self.min_length_m = min_length_m
        self.max_rms_m = max_rms_m
        self.inlier_distance_m = inlier_distance_m
        self.normal_tolerance_rad = normal_tolerance_rad
        self.max_translation_m = max_translation_m
        self.max_yaw_rad = max_yaw_rad
        self.segments = tuple(segments)
        ids = set()
        for face in self.segments:
            axis = {"front": 0, "side": 1}.get(face.axis)
            start, end, normal = (np.asarray(value, dtype=float)
                                  for value in (face.start, face.end, face.normal))
            if (axis is None or not face.id or face.id in ids
                    or any(v.shape != (2,) or not np.isfinite(v).all()
                           for v in (start, end, normal))
                    or not np.allclose(np.abs(normal), np.eye(2)[axis], rtol=0, atol=1e-9)
                    or abs((end - start)[axis]) > 1e-9
                    or np.linalg.norm(end - start) == 0):
                raise ValueError("Expected unique, axis-aligned timber faces with unit normals")
            ids.add(face.id)

    def _extract(self, points):
        # Keep beam order. An invalid beam or a discontinuity ends a cluster.
        finite = np.isfinite(points).all(axis=1)
        jump = np.linalg.norm(np.diff(points, axis=0), axis=1)
        breaks = (jump > self.cluster_distance_m) | ~finite[:-1] | ~finite[1:]
        pending = list(reversed(np.split(points, np.flatnonzero(breaks) + 1)))
        while pending:
            cluster = pending.pop()
            if len(cluster) < self.min_points:
                continue
            center = cluster.mean(axis=0)
            offsets = cluster - center
            _, vectors = np.linalg.eigh(offsets.T @ offsets)
            direction, normal = vectors[:, 1], vectors[:, 0]
            length = float(np.ptp(offsets @ direction))
            if length < self.min_length_m:
                continue
            residuals = np.abs(offsets @ normal)
            if (np.sqrt(np.mean(residuals ** 2)) <= self.max_rms_m
                    and residuals.max() <= self.inlier_distance_m):
                yield _Line(cluster, center, direction, length)
                continue

            # A corner peaks relative to the endpoint chord, whereas TLS
            # residuals can peak at an endpoint of an otherwise usable face.
            chord = cluster[-1] - cluster[0]
            deviations = np.abs((cluster - cluster[0]) @ (-chord[1], chord[0]))
            split = int(np.argmax(deviations))
            if split == 0:
                split = int(np.argmax(residuals))
            if split == 0 or split == len(cluster) - 1:
                pending.append(cluster[1:] if split == 0 else cluster[:-1])
            else:
                pending.extend((cluster[split:], cluster[:split]))

    def _segment_mask(self, points, face, axis, margin):
        lo, hi = sorted((face.start[1 - axis], face.end[1 - axis]))
        return (points[:, 1 - axis] >= lo - margin) & (points[:, 1 - axis] <= hi + margin)

    def _candidates(self, line, prediction, mount):
        xy = np.array((prediction.x, prediction.y))
        normal = np.array((-line.direction[1], line.direction[0]))
        if normal @ (np.array((mount.x, mount.y)) - line.center) < 0:
            normal = -normal
        observed = rotate(normal, prediction.yaw)
        for face in self.segments:
            nx, ny = face.normal
            angle = math.atan2(observed[0] * ny - observed[1] * nx, observed @ face.normal)
            if abs(angle) > min(self.normal_tolerance_rad, self.max_yaw_rad):
                continue
            axis = 0 if face.axis == "front" else 1
            points = xy + rotate(line.points, prediction.yaw + angle)
            shift = face.start[axis] - float(np.median(points[:, axis]))
            if abs(shift) > self.max_translation_m:
                continue
            # The other translation is still unknown. A candidate must be
            # able to overlap the finite face within the local search window.
            mask = self._segment_mask(points, face, axis,
                                      self.max_translation_m + self.inlier_distance_m)
            if mask.sum() >= self.min_points and np.ptp(points[mask, 1 - axis]) >= self.min_length_m:
                yield _Association(line, face, angle, shift)

    def match(self, points, prediction: Pose, mount: Pose) -> TimberMatch:
        """Return an additive map-frame correction at the predicted base pose."""
        points = np.asarray(points, dtype=float)
        if points.size == 0:
            return TimberMatch("no_timber_match")
        if points.ndim != 2 or points.shape[1] != 2:
            raise ValueError("Expected scan-ordered XY points")

        selected = {"front": [], "side": []}
        for line in self._extract(points):
            candidates = sorted(self._candidates(line, prediction, mount), key=lambda c: abs(c.shift))
            if len(candidates) > 1 and abs(candidates[1].shift) - abs(candidates[0].shift) <= self.max_rms_m:
                return TimberMatch("ambiguous_timber_match", mode="ambiguous")
            if candidates:
                best = candidates[0]
                selected[best.face.axis].append(best)

        front, side = selected["front"], selected["side"]
        if not (front or side):
            return TimberMatch("no_timber_match")

        # Use the side alignment for heading. In a front-only match, align
        # the points for the plane-offset measurement and retain the prior yaw.
        headings = side or front
        weights = [len(c.line.points) * c.line.length ** 2 for c in headings]
        fit_yaw = float(np.average([c.angle for c in headings], weights=weights))
        yaw = fit_yaw if side else 0.0

        xy = np.array((prediction.x, prediction.y))
        translation = [0.0, 0.0]
        fitted = []
        for axis, group in enumerate((front, side)):
            if not group:
                continue
            offsets = []
            for c in group:
                mapped = xy + rotate(c.line.points, prediction.yaw + fit_yaw)
                residual = c.face.start[axis] - mapped[:, axis]
                offsets.append(float(np.median(residual)))
                fitted.append((axis, mapped, residual, c.face))
            if max(offsets) - min(offsets) > 2 * self.max_rms_m:
                return TimberMatch("ambiguous_timber_match", mode="ambiguous")
            translation[axis] = float(np.median(offsets))
        if math.hypot(*translation) > self.max_translation_m:
            return TimberMatch("outside_local_fit")

        residuals = []
        ids = []
        for axis, mapped, residual, face in fitted:
            # A partial update cannot use the tangent direction to refine pose.
            margin = self.inlier_distance_m
            if not (front and side):
                margin += self.max_translation_m
            mask = self._segment_mask(mapped + translation, face, axis, margin)
            residual = residual - translation[axis]
            mask &= np.abs(residual) <= self.inlier_distance_m
            if (mask.sum() < self.min_points
                    or np.ptp(mapped[mask, 1 - axis]) < self.min_length_m):
                return TimberMatch("low_timber_overlap")
            residuals.extend(residual[mask])
            ids.append(face.id)

        rms = float(np.sqrt(np.mean(np.square(residuals))))
        if rms > self.max_rms_m:
            return TimberMatch("high_timber_residual", inliers=len(residuals), rms_m=rms)
        mode = "both" if front and side else ("front_only" if front else "side_only")
        return TimberMatch(
            "accepted" if mode == "both" else "accepted_partial",
            inliers=len(residuals), rms_m=rms, correction=Pose(*translation, yaw),
            wall_normal_xy=None if front and side else ((1., 0.) if front else (0., 1.)),
            mode=mode, constrained=(bool(front), bool(side), bool(side)),
            segments=tuple(dict.fromkeys(ids)),
        )
