"""Coordinated moving-base interception, simulation only. No device interface."""

import math
from dataclasses import dataclass, replace

import numpy as np

from tools.localization.core import rotate

from .approach import EXIT, R_PICK
from .arm import DT, THETA
from .sequence import CARRY, DWELL, POS, Feedback, Pickup, Reference
from .servo import ServoArm


def point_velocity(xy, pose, twist):
    """World velocity of an arm-fixed point, including yaw times lever arm."""
    x, y = xy - pose[:2]
    return twist[:2] + twist[2] * np.array([-y, x])


@dataclass(frozen=True, kw_only=True)
class MovingFeedback(Feedback):
    pose: np.ndarray
    twist: np.ndarray
    stamp: float


class RunningPickup(Pickup):
    """Only this offline benchmark accepts measured base motion. Track in
    odom up to seating, then preserve the grip relative to the moving body.
    """

    grip_local = None

    def accepts_base(self, now, arm):
        return (
            isinstance(arm, MovingFeedback)
            and not arm.stopped
            and 0 <= now - arm.stamp <= 0.020
            and np.shape(arm.twist) == np.shape(arm.pose) == (3,)
            and np.isfinite([*arm.pose, *arm.twist]).all()
            and 0 < np.linalg.norm(arm.twist[:2]) <= 0.75
            and abs(arm.twist[2]) <= 1.5
        )

    def tick(self, now, arm, frame, check_reach):
        if not self.finished and self.grip_local is not None and self.accepts_base(now, arm):
            self.lock_xy = arm.pose[:2] + rotate(self.grip_local, arm.pose[2])
        ref = super().tick(now, arm, frame, check_reach)
        if ref and self.phase in ("probe", "lift"):
            if self.grip_local is None:
                self.grip_local = rotate(ref.xy - arm.pose[:2], -arm.pose[2])
            return replace(ref, velocity=point_velocity(ref.xy, arm.pose, arm.twist))
        return ref


class BlockedStep(ValueError):
    """The next joint reference was rejected before advancing the plant."""


class MovingArm(ServoArm):
    """Propagate the final camp pose continuously. No starting joint reset
    to the ball, no position or velocity of the real sphere in this class.
    """

    def __init__(self, robot, start, core):
        super().__init__(robot, start[5], start[4] - robot.z_floor, dock=start[:3], core=core)
        self.q[0] = self.initial_theta = start[3]
        self.tip = self.fk(self.q)
        self.initial_gap = self.z_target
        self.t = 0.0
        self.twist = np.zeros(3)
        self.view_gap = 0.075
        self.view_r = R_PICK + 0.008
        self.exit = EXIT

    def stage(self, bypass=False):
        # Turn high over the chassis before moving down. A small outward
        # offset leaves the inner edge of the floor ball visible.
        u = min(1.0, self.t / 1.40)
        omega = (THETA - self.initial_theta) * 30 * u**2 * (1.0 - u) ** 2 / 1.40
        vr = np.clip(10.0 * (self.view_r - self.q[2]) - 1.25 * self.velocity[1], -0.20, 0.20)
        gap = self.initial_gap if self.t < 1.40 else self.initial_gap - 0.015 if bypass else self.view_gap
        return self.drive_axes(omega, vr, gap)

    def move(self, ref, pose, twist, *, compensate=True, bypass=False):
        old = self.tip
        if ref is None:
            q, rates = self.stage(bypass)
        else:
            if self.z_target != ref.gap:
                self.z_target, self.z_start, self.z_time = ref.gap, self.q[1] - self.robot.z_floor, 0.0
            self.z_time += DT
            motion = point_velocity(self.tip[:2], self.dock, self.twist) if compensate else np.zeros(2)
            q, rates = self.advance(replace(ref, velocity=ref.velocity - motion))
        if not self.clear(self.q, q):
            raise BlockedStep(f"arm/chassis at {self.t:.3f}, {q}")
        self.q, self.velocity = q, rates
        self.dock, self.twist = pose, twist
        self.tip = self.fk(q)
        self.vxy = (self.tip[:2] - old[:2]) / DT
        self.t = round(self.t + DT, 6)

    def future(self, route, xy, velocity, gap, seat_left=DWELL):
        """Forecast both the base transform and the measured ball trajectory."""
        remaining = (
            max(0.0, self.descent_time(self.z_start) - self.z_time)
            if self.z_target == 0.0
            else self.descent_time(gap)
        )
        end = remaining + seat_left
        if self.t + end > self.exit:
            return "arc_end"
        previous = self.q
        last = 0.0
        for dt in np.linspace(0.0, end, max(2, math.ceil(end / 0.10) + 1))[1:]:
            dock = route(self.t + dt)
            goal = xy + dt * velocity
            try:
                q = np.array(self.robot.solve(dock, goal, self.robot.z_floor, previous[0]))
            except ValueError:
                return "reach"
            if not self.clear(previous, q):
                return "arm_clearance"
            if (
                abs(q[2] - previous[2]) > self.rmax * (dt - last) + POS
                or abs(q[0] - previous[0]) > 3 * (dt - last) + 0.012
            ):
                return "joint_speed"
            previous, last = q, dt
        if not self.clear(q, q + [0.0, CARRY, 0.0]):
            return "lift_path"
        return None

    def carry(self, grip):
        xy = self.dock[:2] + rotate(grip, self.dock[2])
        return Reference(xy, point_velocity(xy, self.dock, self.twist), CARRY, True)
