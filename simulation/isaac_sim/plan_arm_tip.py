"""Plan a base_link XYZ goal with the upper-board C core and check its path against USD."""
import argparse
import ctypes as ct
from pathlib import Path

import numpy as np
from pxr import Usd
from arm_collision import ArmChassisClearance
from keyboard_arm import CLEARANCE_M, Z_TRACKING_MARGIN_M, KeyboardArm
from upper_motion import DEFAULT_ASSET, DEFAULT_URDF, LINKS


class Pose(ct.Structure):
    _fields_ = [(name, ct.c_float) for name in ("theta", "z", "r", "gripper")]

    def array(self):
        return np.array([getattr(self, key) for key, _ in self._fields_])


class PathResult(ct.Structure):
    _fields_ = [("count", ct.c_uint), ("waypoint", Pose * 4)]


class Obstacle(ct.Structure):
    _fields_ = [(name, ct.c_float * 3) for name in ("low", "high")]


def obstacle_array(boxes):
    return (Obstacle * len(boxes))(*(Obstacle(tuple(lo), tuple(hi)) for lo, hi in boxes))


class Planner:
    def __init__(self, library):
        self.lib = ct.CDLL(str(library.resolve()))
        self.lib.arm_plan_tip.argtypes = [Pose, ct.POINTER(ct.c_float), ct.POINTER(PathResult)]
        self.lib.arm_plan_tip.restype = ct.c_bool
        self.lib.arm_segment_clear.argtypes = [Pose, Pose]
        self.lib.arm_segment_clear.restype = ct.c_bool

        self.lib.arm_plan_tip_near.argtypes = [Pose, ct.POINTER(ct.c_float),
            ct.POINTER(Obstacle), ct.c_uint, ct.POINTER(PathResult)]
        self.lib.arm_plan_tip_near.restype = ct.c_bool
        self.lib.arm_segment_clear_near.argtypes = [Pose, Pose, ct.POINTER(Obstacle), ct.c_uint]
        self.lib.arm_segment_clear_near.restype = ct.c_bool

    def clear(self, a, b, boxes):
        return self.lib.arm_segment_clear_near(Pose(*a), Pose(*b), obstacle_array(boxes), len(boxes))

    def plan(self, start, target, boxes=()):
        out = PathResult()
        xyz = (ct.c_float * 3)(*target)
        if self.lib.arm_plan_tip_near(Pose(*start), xyz, obstacle_array(boxes), len(boxes), ct.byref(out)):
            return [out.waypoint[i].array() for i in range(out.count)]
        return []


def check_reference(body, detail, route, target):
    for a, b in zip(route, route[1:]):
        if body.segment(a, b, CLEARANCE_M) is not None:
            raise ValueError("Route intersects a URDF collision proxy")
        for shift in (0., Z_TRACKING_MARGIN_M):
            offset = np.array([0., shift, 0., 0.])
            if detail.segment_blocked(a-offset, b-offset, CLEARANCE_M):
                raise ValueError("Route intersects detailed chassis geometry")
    actual_tip = body.world(route[-1])[LINKS[-1]][:3, 3]
    np.testing.assert_allclose(actual_tip, target, atol=3e-6, rtol=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--start", type=float, nargs=4, metavar=("DEG", "Z", "R", "GRIP"),
                        default=[-180., 0., .10, 0.])
    parser.add_argument("--xyz", required=True, nargs=3, type=float, metavar=("X", "Y", "Z"))
    args = parser.parse_args()
    start = np.array(args.start)
    start[0] = np.deg2rad(start[0])
    route = Planner(args.library).plan(start, args.xyz)
    if not route:
        parser.exit(2, "No route within model limits and clearance\n")
    arm = KeyboardArm(DEFAULT_URDF, DEFAULT_ASSET)
    stage = Usd.Stage.Open(str(DEFAULT_ASSET))
    detail = ArmChassisClearance(stage.GetDefaultPrim(), arm.body)
    check_reference(arm.body, detail, route, args.xyz)
    for pose in route:
        print(f"theta={np.rad2deg(pose[0]):.2f} deg  Z={pose[1]:.4f}  R={pose[2]:.4f}  grip={pose[3]:.4f} m")


if __name__ == "__main__":
    main()
