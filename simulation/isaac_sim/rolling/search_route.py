"""Choose a moving rendezvous from anonymous range tracks before camera lock."""

import math

import numpy as np
from fast_four_ball import BASE_Z
from scipy.interpolate import BPoly
from scipy.spatial import ConvexHull

from .approach import R_PICK, SCAN_END, STAGE, ZERO, Cue, blend
from .arm import THETA


class Footprint:
    """Conservative planar envelope of the low boxes used by the independent audit.

    A single circumscribed radius would exceed the deployed arm reach and
    prevent any pickup. Tabulate the support (walls) and the inflated radial
    limit (floor balls) separately, including the chassis corners.
    """

    def __init__(self, robot):
        c, e = robot.bounds.fixed
        low = c[:, 2] - e[:, 2] + BASE_Z < 0.105
        corners = np.array([[-1, -1], [-1, 1], [1, 1], [1, -1]])
        points = (c[low, None, :2] + e[low, None, :2] * corners).reshape(-1, 2)
        hull = ConvexHull(points)
        self.scale = 1440 / (2 * math.pi)
        angle = np.arange(1440) / self.scale
        directions = np.stack([np.cos(angle), np.sin(angle)], 1)
        self.support = (directions @ points[hull.vertices].T).max(1)
        planes = hull.equations
        reach = (robot.radius + 0.012 - planes[:, 2]) / np.maximum(directions @ planes[:, :2].T, 1.0e-9)
        self.radius = reach.min(1)

    def index(self, angle):
        return np.rint(angle * self.scale).astype(int) % len(self.radius)

    def clear_path(self, curve, start, end, neighbors):
        """Check the full exit, including the portion inside the trench."""
        t = np.linspace(start, end, 1 + math.ceil((end - start) / 0.03))
        pose = curve(t)
        for q in neighbors:
            delta = q.at(t[:, None]) - pose[:, :2]
            angles = np.arctan2(delta[:, 1], delta[:, 0]) - pose[:, 2]
            if np.any(np.linalg.norm(delta, axis=1) <= self.radius[self.index(angles)] + q.margin):
                return False
        return True


class Rendezvous:
    """Approach the measured ball on a tangent. The end of the return
    and the trench are independent of which supply was seen.
    """

    def __init__(self, scan, cue, reach, side, angle, spin, hull, via=None):
        self.scan, self.cue = scan, cue
        self.reach, self.side = reach, side
        self.angle = math.radians(angle)
        self.spin = spin
        self.hull = hull
        self.via = via
        away = max(0.0, 1.8 - cue.at(5.0)[1])
        self.focus = round(4.95 + 1.55 * away if via is None else 5.60 + 1.36 * away, 2)
        self.exit = round(self.focus + 3.20, 2)
        self.gate = round(self.exit + 4.10 + 1.30 * away, 2)
        self.end = round(self.gate + 2.85, 2)
        self.away = away
        self.corrections = []

    def _connect(self):
        # Building polynomial segments for every discarded angle dominates
        # the planning time. Only the feasible arcs need these joins.
        at_start = [self.arc(self.focus, i) for i in range(3)]
        at_end = [self.arc(self.exit, i) for i in range(3)]
        # Turn later on long southbound approaches. The scanner can then
        # observe a closer arc before the supply leaves its field of view.
        first = self.scan if self.via is None else self.via
        u = first.x[-1]
        self.entry = blend(
            u,
            self.focus,
            [first(u, i) for i in range(3)],
            at_start,
            [
                -0.06 if self.via is None else 0.0,
                -0.02 if self.via is None else 0.04,
                min(0.35, 0.16 * self.away),
            ],
        )
        gate = [STAGE, [0.12, 0.0, 0.0], ZERO]
        self.finish = blend(self.exit, self.gate, at_end, gate, [0.035, -0.035, 0.27])
        self.trench = BPoly.from_derivatives(
            [self.gate, self.end], [gate, [[2.43, STAGE[1], STAGE[2]], ZERO, ZERO]]
        )

    def arc(self, t, order=0):
        theta = self.angle - self.spin * (t - self.focus)
        x = self.reach * np.cos(theta) - self.side * np.sin(theta)
        y = self.reach * np.sin(theta) + self.side * np.cos(theta)
        if order == 0:
            cx, cy = self.cue.xy
            vx, vy = self.cue.velocity
            return np.stack(
                (
                    cx + vx * (t - self.cue.stamp) - x,
                    cy + vy * (t - self.cue.stamp) - y,
                    theta - THETA - math.pi,
                ),
                -1,
            )
        if order == 1:
            vx, vy = self.cue.velocity
            return np.stack((vx - self.spin * y, vy + self.spin * x, np.full_like(x, -self.spin)), -1)
        return np.stack((x * self.spin**2, y * self.spin**2, np.zeros_like(x)), -1)

    def __call__(self, t, order=0):
        if t < SCAN_END:
            return self.scan(t, order)
        if t < self.focus:
            pose = self.entry(t, order)
        elif t < self.exit:
            pose = self.arc(t, order)
        elif t < self.gate:
            pose = self.finish(t, order)
        else:
            return self.trench(min(t, self.end), order)
        for correction in self.corrections:
            if t >= correction.x[0]:
                pose[:2] += correction(t, order)
        return pose

    def update(self, now, settle, measurement, *, fraction=1.0):
        """Continuous XY-only correction, ending at the original gate."""
        if not SCAN_END <= now < settle < self.exit or not 0.0 < fraction <= 1.0:
            return False
        reference = self.cue
        position = measurement.at(settle) - reference.at(settle)
        velocity = measurement.velocity - reference.velocity
        for old in self.corrections:
            position -= old(settle)
            velocity -= old(settle, 1)
        position *= fraction
        velocity *= fraction
        final = position + (self.exit - settle) * velocity
        if (
            not np.isfinite([*position, *velocity, *final]).all()
            or max(np.linalg.norm(position), np.linalg.norm(final)) > 0.065
        ):
            return False
        z = np.zeros(2)
        change = BPoly.from_derivatives(
            [now, settle, self.exit, self.gate],
            [[z, z, z], [position, velocity, z], [final, velocity, z], [z, z, z]],
        )
        # Accept a refinement only if the *corrected* path still leaves
        # enough motion, steering speed and measured obstacle clearance.
        for a, b, curve, carrying in (
            (now, self.focus, self.entry, False),
            (max(now, self.focus), self.exit, self.arc, True),
            (self.exit, self.gate, self.finish, True),
        ):
            if b <= a:
                continue
            stamps = np.linspace(a, b, 1 + math.ceil((b - a) / 0.03))
            states = np.asarray([curve(stamps, i) for i in range(3)])
            for delta in [*self.corrections, change]:
                for i in range(3):
                    states[i, :, :2] += delta(stamps, i)
            obstacles = self.neighbors if carrying else [*self.neighbors, measurement]
            if not np.isfinite(quality(stamps, states[:, None], obstacles, carrying, self.hull)[0]):
                return False
        self.corrections.append(change)
        return True

    def evaluate(self, neighbors, *, outside=False):
        """Screen the moving arc first, then the two independent blends."""
        t = np.linspace(self.focus, self.exit, 51)
        target = self.cue.at(t[:, None])
        if np.min(target) < 0.104 or target[:, 0].max() > 1.86 or target[:, 1].max() > 2.48:
            return None
        other = [c for c in neighbors if c is not self.cue]
        self.neighbors = other
        if any(np.linalg.norm(target - c.at(t[:, None]), axis=1).min() < 0.11 + c.margin for c in other):
            return None
        arc = quality(t, np.array([self.arc(t, i) for i in range(3)])[:, None], other, True, self.hull)[0]
        if not np.isfinite(arc):
            return None
        self._connect()
        entry, score_in = best_blend(
            self.entry, neighbors, False, self.hull, shifts=OUTSIDE if outside else SHIFTS
        )
        if entry is None:
            return None
        finish, score_out = best_blend(self.finish, other, True, self.hull)
        if finish is None:
            return None
        if not self.hull.clear_path(self.trench, self.gate, self.end, other):
            return None
        if self.via is not None:
            entry = BPoly(
                np.concatenate([self.via.c, entry.c], axis=1), [SCAN_END, self.via.x[-1], self.focus]
            )
        self.entry, self.finish = entry, finish
        return self.gate + score_in + arc + score_out


# Midpoint shifts for joining otherwise compatible interception arcs.
# Keep position, velocity and acceleration at both ends unchanged.
SHIFTS = np.array(
    [
        [0, 0, 0],
        [0, 0, 0.26],
        [0, 0, -0.26],
        [-0.10, 0.10, -0.25],
        [0.11, 0, 0],
        [0, 0.15, -0.20],
        [0.08, -0.075, 0.20],
        [0.03, 0.025, 0.12],
        [-0.10, 0, 0.15],
        [0.16, 0.10, -0.25],
        [-0.05, 0.12, 0.14],
        [0.06, -0.14, -0.24],
        [0.10, 0.10, 0.25],
        [-0.11, -0.055, -0.12],
        [0.02, 0.16, 0.32],
        [0.02, 0.18, -0.3],
        [-0.025, 0.02, -0.45],
        [0.12, -0.06, -0.28],
    ]
)
# An incoming ball can close the gap to the original row before the
# chassis passes it. Sweep farther east in the middle of the approach.
OUTSIDE = np.array(
    [[x, y, h] for x in (0.185, 0.21, 0.235) for y in (-0.035, 0.015, 0.060) for h in (-0.18, -0.02, 0.16)]
)
U = np.linspace(0, 1, 71)
BUMP = np.array(
    [
        64 * U**3 * (1 - U) ** 3,
        192 * U**2 * (1 - U) ** 2 * (1 - 2 * U),
        64 * (6 * U - 36 * U**2 + 60 * U**3 - 30 * U**4),
    ]
)


def quality(t, states, neighbors, carrying, hull):
    from diamond_planner import wheel_vectors

    pose, v, acc = states
    x, y, h = np.moveaxis(pose, -1, 0)
    clear = np.minimum.reduce([x.min(1) - 0.038, 1.962 - x.max(1), y.min(1) - 0.038, 3.37 - y.max(1)])
    speed = np.linalg.norm(v[:, :, :2], axis=2)
    low = speed.min(axis=1)
    legal = (clear > 0.393) & (speed.max(1) < 0.73) & (abs(v[:, :, 2]).max(1) < 1.48)
    scores = np.full(len(pose), np.inf)
    if not legal.any():
        return scores
    # The 38 mm timber is inside the court. Cover nearby inner corners
    # too, until the separate, straight trench leg takes over.
    i = hull.index(-h)
    legal &= np.all(
        (x > 0.056 + hull.support[(i + 720) % 1440])
        & (x < 1.944 - hull.support[i])
        & (y > 0.056 + hull.support[(i + 1080) % 1440]),
        axis=1,
    )
    legal &= (np.linalg.norm(acc[:, :, :2], axis=2).max(1) < 0.90) & (abs(acc[:, :, 2]).max(1) < 2.8)
    if carrying:
        legal &= low > 0.066
    for neighbor in neighbors:
        if not legal.any():
            return scores
        delta = neighbor.at(t[:, None]) - pose[:, :, :2]
        distance = np.linalg.norm(delta, axis=2)
        direction = np.arctan2(delta[:, :, 1], delta[:, :, 0]) - h
        legal &= np.all(distance > hull.radius[hull.index(direction)] + neighbor.margin, axis=1)
        clear = np.minimum(clear, distance.min(1) - 0.0325)
    if not legal.any():
        return scores
    view = states[:, legal].reshape(3, -1, 3)
    wheels, deriv = wheel_vectors(lambda _, i: view[i], t)
    spin = abs(wheels[:, :, 0] * deriv[:, :, 1] - wheels[:, :, 1] * deriv[:, :, 0]) / np.maximum(
        np.sum(wheels * wheels, axis=2), 1e-10
    )
    demand = spin.reshape(legal.sum(), -1).max(1)
    scores[legal] = np.where(
        demand < 8.0,
        0.035 * demand - 1.2 * np.minimum(clear[legal], 0.55) - 0.55 * np.minimum(low[legal], 0.14),
        np.inf,
    )
    return scores


def best_blend(curve, neighbors, carrying, hull, *, shifts=SHIFTS):
    duration = curve.x[1] - curve.x[0]
    t = curve.x[0] + U * duration
    base = np.asarray([curve(t, i) for i in range(3)])[:, None]
    change = (BUMP / np.array([1.0, duration, duration**2])[:, None])[:, None, :, None] * shifts[
        None, :, None, :
    ]
    scores = quality(t, base + change, neighbors, carrying, hull) + 0.05 * np.linalg.norm(shifts, axis=1)
    i = int(scores.argmin())
    if not np.isfinite(scores[i]):
        return None, None
    curve.c[3, 0] += (64 / 20) * shifts[i]
    return curve, scores[i]


def choose(scan, tracks, robot, as_of=SCAN_END, *, reserve_motion=False):
    """Ranks feasible paths. No knowledge of release direction, ID, or true ball position."""
    good = []
    for tr in tracks.candidates(as_of):
        x, y = tr.cue.at(6.0)
        if 0.100 < x < 1.88 and 0.100 < y < 2.42:
            good.append(tr)
    if not good:
        return None, None
    # A glancing contact can leave a supply on its mark, behind the
    # scanner. Reserve the three known map locations, never plant poses.
    others = obstacles(tracks, robot)
    hull = Footprint(robot)
    best = None
    turns = (
        None,
        (0.8, [1.245, 2.799, -0.558], [-0.269, -0.257, -1.114]),
        (0.9, [1.219, 2.793, -0.589], [-0.281, -0.151, -1.066]),
    )
    # A shallower turn can fit between a wall and a second rolling ball.
    # Search these slower arcs only when the usual moving pickup cannot fit.
    extended = (None, turns[1], (1.8, [1.21, 2.308, -1.2], [0.0, -0.51, -0.45]))
    for index, turn in enumerate(turns + extended + (None,)):
        outside = index == len(turns) + len(extended)
        via = None
        if turn:
            # First turn into the long southbound leg. An intermediate
            # tangent can avoid a steering reversal on the way to a far ball.
            duration, pose, velocity = turn
            via = blend(
                SCAN_END,
                SCAN_END + duration,
                [scan(SCAN_END, i) for i in range(3)],
                [pose, velocity, ZERO],
                ZERO,
            )
            via, _ = best_blend(via, others, False, hull)
            if via is None:
                continue
        for track in good:
            cue = track.cue
            if outside:
                if cue.velocity[1] <= 0.005 or cue.at(5.0)[1] < 1.35:
                    continue
                angles = (-77, -85, -93, -97, -101, -105, -112, -120, -125)
                rates = (0.225, 0.245, 0.275, 0.32, -0.225, -0.28)
            elif index < len(turns):
                angles = (-77, -54, -93, -34, -108, -18, -125, -65, -145, -72)
                rates = (0.34, 0.245, 0.45, -0.28, -0.225)
            else:
                angles = (-112, -105, -97, -87, -130, -140, -38, -24, -15, -154)
                rates = (0.17, -0.174, 0.2, -0.2, -0.29)
                if reserve_motion:
                    angles += (-125, -118, -146)
                    rates += (0.25, 0.28, 0.32)
            for angle in angles:
                for spin in rates:
                    plan = Rendezvous(scan, cue, robot.reach0 + R_PICK, robot.side, angle, spin, hull, via)
                    if reserve_motion:
                        # Reserve the full travel used by the independent
                        # wheel-run check before considering a visual update.
                        points = plan.arc(np.linspace(plan.focus, plan.exit, 33))[:, :2]
                        if np.linalg.norm(np.diff(points, axis=0), axis=1).sum() < 0.30:
                            continue
                    cost = plan.evaluate(others, outside=outside)
                    if cost is not None:
                        cost += track.sigma_v * 180 + cue.rms * 35
                        if best is None or cost < best[0]:
                            best = (cost, track, plan)
        if best is not None:
            break
    return (None, None) if best is None else best[1:]


def obstacles(tracks, robot):
    marks = [
        Cue(np.array(robot.field.supplies[name][:2]), np.zeros(2), 0.0, 0, 0.0)
        for name in ("Red01", "Red02", "Red03")
    ]
    return [*tracks.obstacles(), *marks]
