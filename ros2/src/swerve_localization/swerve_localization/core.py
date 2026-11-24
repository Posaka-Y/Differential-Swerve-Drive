"""Deterministic 2-D localization against surveyed line segments (SI units)."""
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np


def wrap(angle):
    return (angle + math.pi) % (2 * math.pi) - math.pi


def rotation(angle):
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[c, -s], [s, c]])


@dataclass(frozen=True)
class Wall:
    name: str
    ends: np.ndarray
    axes: frozenset

    @property
    def normal(self):
        x, y = self.ends[1] - self.ends[0]
        return np.array([y, -x]) / math.hypot(x, y)


def load_course(path):
    data = json.loads(Path(path).read_text())
    if data.get('schema') != 'course-v1' or data.get('anchor') != 'surveyed':
        raise ValueError('expected a surveyed course-v1 file')
    walls = {}
    for item in data['walls']:
        name = item['id']
        ends = np.array([item['p0'], item['p1']], dtype=float)
        axes = frozenset(item['observes'])
        if (not name or name in walls or ends.shape != (2, 2) or not np.isfinite(ends).all()
                or np.linalg.norm(ends[1] - ends[0]) < .05 or not axes
                or not axes <= {'x', 'y', 'yaw'}):
            raise ValueError(f'invalid wall: {name}')
        wall = Wall(name, ends, axes)
        # Distance is one projection. A claimed single-axis observation must
        # actually lie on that axis, otherwise the two coordinates are coupled.
        if len(axes & {'x', 'y'}) == 1:
            omitted = 0 if 'y' in axes else 1
            if abs(wall.normal[omitted]) > .01:
                raise ValueError(f'distance normal disagrees with observes: {name}')
        walls[name] = wall
    if not walls:
        raise ValueError('course has no walls')
    return tuple(walls.values())


@dataclass(frozen=True)
class OdomSample:
    stamp: float
    pose: tuple
    generation: tuple = ()
    sequence: int | None = None
    valid: bool = True


class CourseFilter:
    """Single chronological pose estimate. Timing and I/O belong to the adapter."""

    def __init__(self, walls, laser):
        self.walls = walls
        self.laser = np.asarray(laser, dtype=float)
        if self.laser.shape != (3,) or not np.isfinite(self.laser).all():
            raise ValueError('laser extrinsics must contain finite x, y and yaw')
        self.pose = None
        self.cov = None
        self.odom = self.raw_odom = None
        self.stamp = None
        self.segment = 0
        self.lost = False
        self.last_walls = {}
        self.rejected = 0
        self.rejected_scans = 0

    def initialize(self, odom, course_pose):
        if (not odom.valid or not math.isfinite(odom.stamp) or np.asarray(odom.pose).shape != (3,)
                or np.asarray(course_pose).shape != (3,) or not np.isfinite(odom.pose).all()
                or not np.isfinite(course_pose).all()):
            raise ValueError('initial pose and ODOM must be valid')
        self.pose = np.array(course_pose, dtype=float)
        self.pose[2] = wrap(self.pose[2])
        self.cov = np.diag(np.square([.02, .02, math.radians(2)]))
        self.odom = self.raw_odom = odom
        self.stamp = odom.stamp
        self.segment += 1
        self.lost = False
        self.last_walls.clear()
        self.rejected_scans = 0

    def invalidate(self):
        if self.pose is not None and not self.lost:
            self.segment += 1
        self.lost = self.pose is not None

    def predict(self, sample, *, max_gap=.050000001):
        if self.pose is None or self.lost:
            return
        prev = self.raw_odom
        dt = sample.stamp - prev.stamp
        if (not sample.valid or sample.generation != prev.generation or not 0 < dt <= max_gap
                or not np.isfinite(sample.pose).all()
                or (prev.sequence is not None and sample.sequence != ((prev.sequence + 1) & 0xffffffff))):
            self.invalidate()
            return
        self.raw_odom = sample
        self.advance(sample)

    def advance(self, sample):
        """Advance to a verified interpolated scan pose, or the next raw sample."""
        if self.pose is None or self.lost or sample.stamp <= self.stamp:
            return
        if not math.isfinite(sample.stamp) or not np.isfinite(sample.pose).all():
            self.invalidate()
            return
        dt = sample.stamp - self.stamp
        delta = np.subtract(sample.pose, self.odom.pose)
        body = rotation(-self.odom.pose[2]) @ delta[:2]
        dyaw = wrap(delta[2])
        world = rotation(self.pose[2]) @ body
        self.pose[:2] += world
        self.pose[2] = wrap(self.pose[2] + dyaw)
        f = np.eye(3)
        f[:2, 2] = [-world[1], world[0]]
        # Variance grows with elapsed time and distance, independent of sample rate.
        q = np.diag([1e-6 * dt + 2.5e-5 * np.linalg.norm(body)] * 2
                    + [math.radians(.1)**2 * dt + math.radians(.3)**2 * np.linalg.norm(body)
                       + 1e-4 * abs(dyaw)])
        self.cov = f @ self.cov @ f.T + q
        self.odom, self.stamp = sample, sample.stamp

    def fuse(self, stamp, wall, ends, angle, distance, rms, n, length, score_only=False):
        if self.pose is None or self.lost or stamp != self.stamp or stamp <= self.last_walls.get(wall.name, -math.inf):
            return False
        ends = np.asarray(ends)
        if (ends.shape != (2, 2) or not np.isfinite(ends).all()
                or not np.isfinite([angle, distance, rms, n, length]).all()
                or distance <= 0 or rms < 0 or n < 2 or length < .2):
            return False
        heading = self.pose[2]
        arm = rotation(heading) @ self.laser[:2]
        origin = self.pose[:2] + arm
        n_map = wall.normal
        predicted_d = float(n_map @ (wall.ends[0] - origin))
        if predicted_d < 0:
            n_map, predicted_d = -n_map, -predicted_d
        phi = wrap(math.atan2(n_map[1], n_map[0]) - heading - self.laser[2])

        tangent = wall.ends[1] - wall.ends[0]
        span = np.linalg.norm(tangent)
        tangent /= span
        scan_ends = origin + np.asarray(ends) @ rotation(heading + self.laser[2]).T
        projected = (scan_ends - wall.ends[0]) @ tangent
        overlap = min(span, max(projected)) - max(0, min(projected))
        if overlap < .2 or abs(wrap(angle - phi)) > math.radians(8) or abs(distance - predicted_d) > .15:
            return False

        h, residual, variances = [], [], []
        if wall.axes & {'x', 'y'}:
            h.append([-n_map[0], -n_map[1], -n_map @ np.array([-arm[1], arm[0]])])
            residual.append(distance - predicted_d)
            variances.append(max(.005, rms / math.sqrt(n))**2)
        if 'yaw' in wall.axes:
            h.append([0, 0, -1])
            residual.append(wrap(angle - phi))
            variances.append(max(math.radians(.15), 3 * rms / (length * math.sqrt(n)))**2)
        h, residual, r = np.array(h), np.array(residual), np.diag(variances)
        cost = self.measure(h, residual, r, score_only=score_only)
        if cost is False or score_only:
            return cost
        self.last_walls[wall.name] = stamp
        return True

    def measure(self, h, residual, r, *, score_only=False, adjust=None):
        """Apply a linearized feature at the current prediction time."""
        if self.pose is None or self.lost:
            return False
        h, residual, r = np.asarray(h), np.asarray(residual), np.asarray(r)
        s = h @ self.cov @ h.T + r
        cost = float(residual @ np.linalg.solve(s, residual))
        if cost > (9.21 if len(h) == 2 else 6.63):
            return False
        if score_only:
            return cost
        k = np.linalg.solve(s, h @ self.cov).T
        if adjust is not None:
            # Keep uncertain nuisance states in the innovation covariance
            # while leaving their estimates untouched by this observation.
            k *= np.asarray(adjust, dtype=bool)[:, None]
        self.pose += k @ residual
        self.pose[2] = wrap(self.pose[2])
        a = np.eye(3) - k @ h
        self.cov = a @ self.cov @ a.T + k @ r @ k.T
        return True

    def status(self, now):
        if self.pose is None:
            return 'UNINIT', set(), set()
        if (self.lost or now - self.stamp > .1 or not np.isfinite(self.pose).all()
                or not np.isfinite(self.cov).all()):
            return 'LOST', set(), set()
        active = {name for name, t in self.last_walls.items() if 0 <= now - t <= .5}
        observed = [w for w in self.walls if w.name in active]
        axes = {'yaw'} if any('yaw' in w.axes for w in observed) else set()
        normals = [w.normal for w in observed if w.axes & {'x', 'y'}]
        if normals:
            _, singular, directions = np.linalg.svd(normals, full_matrices=False)
            span = directions[singular >= .10].T
            for i, axis in enumerate(('x', 'y')):
                if np.linalg.norm(np.eye(2)[:, i] - span @ span[i, :]) < .02:
                    axes.add(axis)
        if self.rejected_scans >= 20 or np.any(np.diag(self.cov) > np.square([.10, .05, math.radians(3)])):
            return 'DEGRADED', axes, active
        return ('OK' if axes == {'x', 'y', 'yaw'} else 'DEAD_RECKONING'), axes, active
