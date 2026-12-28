"""Independent geometry and kinematics checks on the 10 ms continuation."""

import math

import numpy as np
from fast_four_ball import BASE_Z, TARGETS

from simulation.match_strategy.geometry import LOW, clearance

from .approach import ACQUIRE
from .driveby import IDX, NAMES


def separation(boxes, points, radius):
    if not len(points):
        return math.inf
    center, ext = boxes
    offset = np.maximum(np.abs(points[:, None] - center) - ext, 0.0)
    return float(np.sqrt(np.min(np.sum(offset**2, axis=2))) - radius)


class Audit:
    def __init__(self, robot):
        self.robot = robot
        self.minima = {}
        self.samples = 0
        self.max_size = 0.0
        self.entry_depth = None
        self.target = IDX
        self.focus = ACQUIRE
        self.last = None
        self.active = np.array([i for i, n in enumerate(NAMES) if n not in TARGETS])

    def record(self, key, value):
        self.minima[key] = min(self.minima.get(key, math.inf), float(value))

    def check(self, a, b, balls, t, held):
        from camp_deposit_bench import yaw_matrix

        r = self.robot
        delta = np.abs(b - a)
        p = (a + b) / 2
        translation = np.linalg.norm(delta[:2])
        base_pad = (translation + 0.5 * delta[2]) / 2
        arm_pad = base_pad + (0.4 * delta[2] + 0.9 * delta[3] + delta[5]) / 2
        why = r.blocked(
            p,
            np.array([0.010 + arm_pad, 0.010 + arm_pad, 0.005 + delta[4] / 2]),
            np.array([0.010 + base_pad, 0.010 + base_pad, 0.005]),
            (),
            held,
        )
        if why:
            return why
        frames = r.body.world(np.r_[p[3:], 0.0])
        rot = yaw_matrix(p[2])
        xyz = np.array([*p[:2], BASE_Z])
        if not r.lib.arm_segment_clear(r.Pose(*a[3:], 0.0), r.Pose(*b[3:], 0.0)):
            return "measured_arm_clearance"
        poses = [(float(q[0]), float(q[1]), math.degrees(q[2])) for q in (a, b)]
        # This swept lower hull also covers all steering angles.
        timber = clearance(*poses)
        self.record("timber_chassis", timber)
        if timber < 0.010:
            return "chassis_timber"
        self.last = balls if self.last is None else self.last
        # Inflate each free ball by half its step travel, in addition to robot motion.
        distance = np.linalg.norm(balls - self.last, axis=1)
        points = ((balls + self.last) / 2 - xyz) @ rot
        self.last = balls
        fixed = self.active
        args = points[fixed]
        shift = distance[fixed].max() / 2
        fixed_clear = separation(r.bounds.fixed, args, r.radius + base_pad + shift)
        self.record("chassis_ball", fixed_clear)
        if fixed_clear < 0.005:
            return "chassis_ball"
        for link, boxes in r.bounds.links.items():
            m = frames[link]
            # Only the catcher may touch the selected sphere. It is never
            # exempt from the chassis, the opposite gripper or other links.
            selected = fixed[fixed != self.target] if link == "r_link_3" and t >= self.focus else fixed
            local = (points[selected] - m[:3, 3]) @ m[:3, :3]
            gap = separation(boxes, local, r.radius + arm_pad + delta[4] / 2 + shift)
            self.record("arm_ball", gap)
            if gap < 0.005:
                return "arm_ball_" + link
        # Independent outline of the chassis, arm and any held supply.
        v = r.outline(p[3:], held)
        self.max_size = max(self.max_size, float(np.ptp(v, axis=0).max()))
        if self.max_size > 1.0:
            return "match_size"
        # The complete low hull, not only its centre, must pass the mouth.
        low = np.asarray(LOW) @ rot[:2, :2].T + p[:2]
        if low[:, 0].max() >= 1.962:
            self.record("trench_side", min(low[:, 1].min() - 2.0, 2.962 - low[:, 1].max()) - base_pad)
        self.entry_depth = float(low[:, 0].min() - 1.962 - base_pad)
        self.samples += 1
        for key, front in r.field.camps.items():
            if key.startswith("Front"):
                d = np.linalg.norm(p[:2] - front[:2]) - r.rim - np.linalg.norm(v[:, :2], axis=1).max()
                if d < 0.010 + arm_pad:
                    return "front"
        if held:
            self.record(
                "grip_ball",
                np.linalg.norm(balls[fixed[fixed != self.target]] - balls[self.target], axis=1).min()
                - 2 * r.radius,
            )
            if self.minima["grip_ball"] < 0.005:
                return "grip_ball"
        return None

    def summary(self):
        return {
            **{k + "_mm": v * 1000 for k, v in self.minima.items()},
            "max_size_mm": self.max_size * 1000,
            "samples": self.samples,
            "entry_depth_mm": None if self.entry_depth is None else self.entry_depth * 1000,
        }
