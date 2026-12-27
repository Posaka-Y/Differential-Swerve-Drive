"""Bounded reference follower for the offline stationary-base experiment.

The C arm swept-volume guard uses the existing CAD collision model.
The vertical speeds come from the 12/17 bench.
Tracking gains, Z acceleration and theta response are study parameters.
"""

import math

import numpy as np
from fast_four_ball import BASE_Z, MARGIN

from .sequence import CARRY, DWELL, POS

DT = 0.010
THETA = math.radians(-110.0)
DOCK = np.array([1.0, 1.90, math.radians(-70.0)])
Z_ACCEL = 1.2


def trapezoid(distance, limit, time=math.inf):
    """Time to rest and unsigned travel, for symmetric acceleration limits."""
    if distance <= 0:
        return 0.0, 0.0
    speed = min(limit, math.sqrt(distance * Z_ACCEL))
    ramp = speed / Z_ACCEL
    total = distance / speed + ramp
    t = min(time, total)
    if t < ramp:
        return total, 0.5 * Z_ACCEL * t * t
    if t <= total - ramp:
        return total, speed * (t - 0.5 * ramp)
    return total, distance - 0.5 * Z_ACCEL * (total - t) ** 2


class Arm:
    def __init__(self, robot, radius, hover, *, fixed=False, slow=False, dock=DOCK):
        self.robot, self.dock = robot, np.asarray(dock)
        self.fixed = fixed
        self.down, self.up, self.rmax = (0.035, 0.035, 0.035) if slow else (0.1327, 0.0823, 0.350)
        self.q = np.array([THETA, robot.z_floor + hover, radius])
        self.velocity = np.zeros(2)  # theta, R
        self.tip = self.fk(self.q)
        self.vxy = np.zeros(2)
        self.z_target = hover
        self.z_start, self.z_time = hover, 0.0
        self.seat_left = DWELL

    @property
    def pose(self):
        return np.r_[self.dock, self.q]

    def fk(self, q):
        # Closed form of Robot.tip from the same URDF. Full FK is checked
        # independently on recorded samples, including the eccentricity.
        angle = self.dock[2] + q[0] + math.pi
        r, side = self.robot.reach0 + q[2], self.robot.side
        c, s = math.cos(angle), math.sin(angle)
        return np.array(
            [
                self.dock[0] + r * c - side * s,
                self.dock[1] + r * s + side * c,
                self.robot.radius + q[1] - self.robot.z_floor,
            ]
        )

    def clear(self, a, b):
        return self.robot.lib.arm_segment_clear(self.robot.Pose(*a, 0.0), self.robot.Pose(*b, 0.0))

    def descent_time(self, height):
        return trapezoid(height, self.down)[0]

    def reach(self, xy, velocity, gap, *, audit=False):
        """Look through expected floor contact, dwell and braking before lowering."""
        if self.z_target == 0:
            remaining = max(0.0, self.descent_time(self.z_start) - self.z_time)
        else:
            remaining = self.descent_time(gap)
        previous = self.q
        end = remaining + self.seat_left + 0.045
        for dt in (remaining, end):
            target = xy + dt * velocity
            try:
                q = np.array(self.robot.solve(self.dock, target, self.robot.z_floor, self.q[0]))
            except ValueError:
                return "reach"
            if self.fixed:
                q[0] = THETA
                if np.linalg.norm(self.fk(q)[:2] - target) > POS:
                    return "lateral"
            if not self.clear(previous, q):
                return "arm_clearance"
            if audit and (blocked := self.external(previous, q, False)):
                return blocked
            if abs(q[2] - self.q[2]) > self.rmax * dt + POS:
                return "speed"
            previous = q
        raised = q + [0.0, CARRY, 0.0]
        if not self.clear(q, raised):
            return "lift_path"
        if audit and (blocked := self.external(q, raised, True)):
            return blocked
        return None

    def external(self, a, b, held):
        from camp_deposit_bench import yaw_matrix

        dq = np.abs(b - a)
        side = (0.9 * dq[0] + dq[2]) / 2
        pad = MARGIN + [side, side, dq[1] / 2]
        pose = np.r_[self.dock, (a + b) / 2]
        field = self.robot.blocked(pose, pad, MARGIN, (), held)
        if field:
            return field
        # Also check the analytic catcher position against the actual FK.
        actual = yaw_matrix(self.dock[2]) @ self.robot.tip(b) + [*self.dock[:2], BASE_Z]
        if np.linalg.norm(actual - self.fk(b)) > 3e-6:
            raise ValueError("catcher FK mismatch")
        return None

    def rates(self, ref, gain=18.0):
        """Convert odom XY velocity feedforward and position error through the tip Jacobian."""
        desired = ref.velocity + gain * (ref.xy - self.tip[:2])
        angle = self.dock[2] + self.q[0] + math.pi
        c, s = math.cos(angle), math.sin(angle)
        omega = 0.0 if self.fixed else (c * desired[1] - s * desired[0]) / (self.robot.reach0 + self.q[2])
        radial = c * desired[0] + s * desired[1] + omega * self.robot.side
        return np.array([np.clip(omega, -3.0, 3.0), np.clip(radial, -self.rmax, self.rmax)])

    def advance(self, ref):
        velocities = self.rates(ref)
        acc = np.array([8.0, 1.5]) * DT
        old = self.velocity
        new = old + np.clip(velocities - old, -acc, acc)
        q = self.q.copy()
        q[[0, 2]] += 0.5 * (new + old) * DT
        dist = self.z_target - self.z_start
        _, travel = trapezoid(abs(dist), self.down if dist < 0 else self.up, self.z_time)
        q[1] = self.robot.z_floor + self.z_start + math.copysign(travel, dist)
        return q, new

    def step(self, ref, *, audit=False):
        if self.z_target != ref.gap:
            self.z_target, self.z_start, self.z_time = ref.gap, self.q[1] - self.robot.z_floor, 0.0
        self.z_time += DT
        q, new = self.advance(ref)
        if not self.clear(self.q, q):
            return "arm_clearance"
        if audit:
            blocked = self.external(self.q, q, ref.suction)
            if blocked:
                return blocked
        tip = self.fk(q)
        self.vxy = (tip[:2] - self.tip[:2]) / DT
        self.q, self.tip, self.velocity = q, tip, new
        return None
