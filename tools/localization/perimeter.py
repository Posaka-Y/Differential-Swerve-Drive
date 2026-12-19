"""Experimental local registration in a centred, axis-aligned timber rectangle."""
import math

import numpy as np

from tools.localization.core import Match, Pose, rotate


class PerimeterMatcher:
    """Only use with a known starting pose. Rectangular scans cannot resolve a half turn."""

    def __init__(self, dimensions):
        self.half = np.asarray(dimensions, dtype=float) / 2
        if self.half.shape != (2,) or not np.isfinite(self.half).all() or min(self.half) <= 0:
            raise ValueError("expected positive inner length and width")

    def match(self, points, prediction, mount):
        if len(points) < 24:
            return Match("too_few_returns")
        origin = np.array([prediction.x, prediction.y])
        delta = np.zeros(3)
        for _ in range(8):
            q = rotate(points, prediction.yaw + delta[2])
            centre = origin + delta[:2]
            xy = q + centre
            # Keep a unique face, clear of corners. Beyond 2.2 m a reflector
            # behind an end board can appear to be a good longitudinal fix.
            gap = self.half - abs(xy)
            axis = np.argmin(abs(gap), axis=1)
            row = np.arange(len(q))
            sign = np.sign(xy[row, axis])
            r = -sign * gap[row, axis]
            valid = ((abs(r) < .090) & (gap[row, 1 - axis] > .09)
                     & ((axis == 1) | (self.half[0] - sign * centre[0] <= 2.2)))
            # A few near-perpendicular returns cannot constrain the missing axis.
            face = 2 * axis + (sign > 0)
            support = np.bincount(face[valid], minlength=4)
            valid &= support[face] >= 12
            count = int(valid.sum())
            if count < max(24, .60 * len(q)):
                return Match("low_overlap", count)
            selected = axis[valid]
            normal = np.eye(2)[selected]
            arm = np.where(selected == 0, -q[valid, 1], q[valid, 0])
            H = np.column_stack((normal, arm))
            axes = np.flatnonzero(normal.sum(axis=0))
            basis = np.eye(3)[:, np.r_[axes, 2]]
            A = H @ basis
            residual = r[valid]
            w = 1 / np.sqrt(1 + (residual / .012)**2)
            s = np.linalg.svd(A * np.sqrt(w[:, None]), compute_uv=False)
            ratio = s[-1] / s[0]
            if ratio < .08:
                return Match("weak_geometry", count, geometry_ratio=ratio)
            lhs = A.T * w
            gain = np.linalg.solve(lhs @ A, lhs)
            step = -basis @ gain @ residual
            delta += step
            # Reproject if the active set has lost an axis.
            delta = basis @ (basis.T @ delta)
            if np.linalg.norm(delta[:2]) > .09 or abs(delta[2]) > math.radians(4):
                return Match("outside_local_fit", count)
            if np.linalg.norm(step) < 1e-5:
                break
        else:
            return Match("no_convergence", count)
        rms = float(np.sqrt(np.mean(residual**2)))
        if rms > .018 or (abs(residual) < .045).sum() < max(24, .60 * len(q)):
            return Match("low_overlap", count, rms, ratio)
        pose = Pose(*(origin + delta[:2]), prediction.yaw + delta[2])
        laser = pose.compose(mount)
        if any(np.any(np.abs([p.x, p.y]) >= self.half) for p in (pose, laser)):
            return Match("outside_free_space", count, rms, ratio)
        # Repeated beams on one board share a displacement. Never divide
        # that term by beam count. Units in the reduced basis are m and rad.
        common = gain @ np.eye(4)[face[valid]]
        cov = max(rms, .010)**2 * (gain @ gain.T) + .005**2 * (common @ common.T)
        cov[-1, -1] += math.radians(.1)**2
        partial = len(axes) == 1
        return Match("accepted_partial" if partial else "accepted", count, rms, ratio,
                     Pose(*delta), tuple(basis[:2, 0]) if partial else None, cov)


class ProjectedFusion:
    """Approximate error-state update at increasing scan stamps, before odom replay."""

    def reset(self):
        self.previous = None
        self.P = np.diag([.005, .005, math.radians(.2)])**2

    def update(self, match, prediction, latest):
        if self.previous is not None:
            dx, dy = prediction.x - self.previous.x, prediction.y - self.previous.y
            F = np.array([[1, 0, -dy], [0, 1, dx], [0, 0, 1]])
            travel = math.hypot(dx, dy) + .25 * abs(prediction.yaw - self.previous.yaw)
            self.P = F @ self.P @ F.T + np.diag([.012, .012, math.radians(.5)])**2 * travel
        B = np.eye(3)
        if match.wall_normal_xy is not None:
            x, y = match.wall_normal_xy
            B = np.array([[x, 0.], [y, 0.], [0., 1.]])
        R = match.measurement_covariance
        S = B.T @ self.P @ B
        K = B @ np.linalg.solve(S + R, S).T
        d = match.correction
        step = K @ (B.T @ [d.x, d.y, d.yaw])
        # Bound the jump at the latest chassis centre, including the yaw lever arm.
        lever = math.hypot(latest.x - prediction.x, latest.y - prediction.y)
        factor = max(1., (math.hypot(*step[:2]) + lever * abs(step[2])) / .008,
                     abs(step[2]) / math.radians(.25))
        K /= factor
        step /= factor
        M = np.eye(3) - K @ B.T
        self.P = M @ self.P @ M.T + K @ R @ K.T
        # A static scan does not independently remeasure extrinsics or board bias.
        floor = np.array([.0015, .0015, math.radians(.04)])**2
        self.P += np.diag(np.maximum(0., floor - self.P.diagonal()))
        self.previous = Pose(prediction.x + step[0], prediction.y + step[1], prediction.yaw + step[2])
        return self.previous
