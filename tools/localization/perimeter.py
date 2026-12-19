"""Experimental local registration in a centred, axis-aligned timber rectangle."""
import math

import numpy as np

from tools.localization.core import Match, Pose, rotate


class PerimeterMatcher:
    """Only use with a known starting pose. Rectangular scans cannot resolve a half turn."""

    def __init__(self, dimensions, *, guarded=False):
        self.guarded = guarded
        self.reset()
        self.half = np.asarray(dimensions, dtype=float) / 2
        if self.half.shape != (2,) or not np.isfinite(self.half).all() or min(self.half) <= 0:
            raise ValueError("expected positive inner length and width")

    def reset(self):
        self.last = None
        self.blind = np.zeros(2)
        self.carry = np.zeros(2)
        self.debt = np.zeros(2)

    def consistent(self, origin, delta, axes):
        # A common drift allowance grows with travel while an axis is invisible.
        # A series of small corrections at rest must still consume one budget.
        travel = np.linalg.norm(origin - self.last) if self.last is not None else 0.
        # The absolute innovation catches abrupt panels even after real slip in
        # the opposite direction. The second test guards cumulative slow motion.
        expected = .5 * self.carry
        allowance = .04 * travel
        remaining = np.sign(self.debt) * np.maximum(0., abs(self.debt) - allowance)
        innovation = delta[:2] - expected
        if (np.any(abs(innovation) > .026 + self.blind)
                or np.any(abs(remaining + innovation) > .034 + self.blind)):
            return False
        self.debt = remaining + innovation
        self.debt[self.blind > 0] = 0.
        self.blind += allowance
        self.blind[axes] = 0.
        self.carry[axes] = delta[axes]
        self.last = origin + .5 * delta[:2]
        return True

    def match(self, points, prediction, mount):
        if len(points) < 24:
            return Match("too_few_returns")
        origin = np.array([prediction.x, prediction.y])
        # Predict the first face along each ray *before* inspecting its range.
        # A far, unreliable end board must not count against side-wall coverage.
        laser = origin + rotate((mount.x, mount.y), prediction.yaw)
        if np.any(abs(origin) >= self.half) or np.any(abs(laser) >= self.half):
            return Match("outside_free_space")
        rays = rotate(points - (mount.x, mount.y), prediction.yaw)
        boundary = np.copysign(self.half, rays)
        scale = np.divide(boundary - laser, rays, out=np.full_like(rays, np.inf), where=rays != 0.)
        axis = np.argmin(scale, axis=1)
        row = np.arange(len(points))
        target = boundary[row, axis]
        face = 2 * axis + (target > 0)
        eligible = (axis == 1) | (abs(target - origin[0]) <= 2.2)
        minimum = max(24, .60 * eligible.sum())
        delta = np.zeros(3)
        for iteration in range(12):
            q = rotate(points, prediction.yaw + delta[2])
            xy = q + origin + delta[:2]
            r = xy[row, axis] - target
            margin = self.half[1 - axis] - abs(xy[row, 1 - axis])
            valid = eligible & (abs(r) < (.09 if iteration < 2 else .045)) & (margin > .09)
            # A few near-perpendicular returns cannot constrain the missing axis.
            support = np.bincount(face[valid], minlength=4)
            valid &= support[face] >= 12
            count = int(valid.sum())
            if count < minimum:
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
            if iteration >= 2 and np.linalg.norm(step) < 1e-5:
                break
        else:
            return Match("no_convergence", count)
        rms = float(np.sqrt(np.mean(residual**2)))
        if rms > .018:
            return Match("low_overlap", count, rms, ratio)
        if self.guarded:
            # Compare independent faces before accepting a common translation.
            # Include the competing plane even if trimmed in the final fit.
            for a in axes:
                distances = []
                for side in (0, 1):
                    mask = eligible & (face == 2*a + side) & (margin > .09) & (abs(r) < .09)
                    if mask.sum() >= 12:
                        distances.append(np.median(r[mask]))
                if len(distances) == 2 and abs(distances[1] - distances[0]) > .026:
                    return Match("suspect_width", count, rms, ratio)
        pose = Pose(*(origin + delta[:2]), prediction.yaw + delta[2])
        laser = pose.compose(mount)
        if any(np.any(np.abs([p.x, p.y]) >= self.half) for p in (pose, laser)):
            return Match("outside_free_space", count, rms, ratio)
        if self.guarded and (abs(delta[2]) > math.radians(1)
                             or not self.consistent(origin, delta, axes)):
            return Match("suspect_innovation", count, rms, ratio)
        # Repeated beams on one board share a displacement. Never divide
        # that term by beam count. Units in the reduced basis are m and rad.
        common = gain @ np.eye(4)[face[valid]]
        cov = max(rms, .010)**2 * (gain @ gain.T) + .005**2 * (common @ common.T)
        cov[-1, -1] += math.radians(.1)**2
        partial = len(axes) == 1
        return Match("accepted_partial" if partial else "accepted", count, rms, ratio,
                     Pose(*delta), tuple(basis[:2, 0]) if partial else None, cov)


def _limit(step, prediction, latest):
    # Bound the jump at the latest chassis centre, including the yaw lever arm.
    lever = math.hypot(latest.x - prediction.x, latest.y - prediction.y)
    return max(1., (math.hypot(*step[:2]) + lever * abs(step[2])) / .008,
               abs(step[2]) / math.radians(.25))


class CappedHalf:
    """Fixed 0.5 gain with the same step bounds as the covariance experiment."""

    def reset(self):
        pass

    def update(self, match, prediction, latest):
        d = match.correction
        step = .5 * np.array([d.x, d.y, d.yaw])
        step /= _limit(step, prediction, latest)
        return Pose(prediction.x + step[0], prediction.y + step[1], prediction.yaw + step[2])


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
        if R is None:
            raise ValueError("ProjectedFusion requires a matcher with measurement covariance")
        S = B.T @ self.P @ B
        K = B @ np.linalg.solve(S + R, S).T
        d = match.correction
        step = K @ (B.T @ [d.x, d.y, d.yaw])
        factor = _limit(step, prediction, latest)
        K /= factor
        step /= factor
        M = np.eye(3) - K @ B.T
        self.P = M @ self.P @ M.T + K @ R @ K.T
        # A static scan does not independently remeasure extrinsics or board bias.
        floor = np.array([.0015, .0015, math.radians(.04)])**2
        self.P += np.diag(np.maximum(0., floor - self.P.diagonal()))
        self.previous = Pose(prediction.x + step[0], prediction.y + step[1], prediction.yaw + step[2])
        return self.previous
