"""python test_camera_four_ball.py LIBRARY  (host build of upper_arm_path; no Blender, no PhysX)"""

import json
import math
import sys
import unittest
from pathlib import Path

import camera_four_ball as cam
import fast_four_ball as fast
import numpy as np

LIBRARY = Path(__file__).parents[2] / "tmp/upper-path/host/libupper_arm_path.so"


class Exact:
    """Stands in for the camera: true ball positions, relative to the true base, seen from the believed base."""

    detect_ms = 0.0

    def __init__(self, hide=(), bias=0.0):
        self.hide, self.bias = hide, bias

    def shoot(self, robot, pose, balls):
        self.pose, self.balls = pose, {k: v for k, v in balls.items() if k not in self.hide}
        return None, Path("none")

    def measure(self, robot, rgb, pose):
        rel = [cam.turn(-self.pose[2], np.asarray(p)[:2] - self.pose[:2]) for p in self.balls.values()]
        return np.array([cam.turn(pose[2], p) + pose[:2] for p in rel])


class Loop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.robot = fast.Robot(LIBRARY)
        cls.plan = json.loads(cam.PLAN.read_text())
        cls.supplies = {k: v for k, v in cls.robot.field.supplies.items() if k.startswith("Red")}

    def case(self, base=(0.0, 0.0, 0.0), balls=None, phase=0.0):
        return {
            "base": {k: np.array(base) for k in fast.TARGETS},
            "balls": balls or {},
            "stamp": 0.0,
            "phase": phase,
        }

    def test_corrects_base_and_ball_errors(self):
        case = self.case((0.010, -0.008, math.radians(0.8)), {"Red09": np.array([0.004, 0.002])}, 0.02)
        for eye, good in ((Exact(), True), (None, False)):
            _, events, picks, _ = cam.execute(self.robot, self.plan, self.supplies, case, eye)
            self.assertEqual([p["stop"] for p in picks], [None] * 4)
            self.assertEqual(all(p["miss_mm"] < 0.5 for p in picks), good, picks)
        self.assertLess(events[-1]["t"], self.plan["events"][-1]["t"] + 0.1)

    def test_no_correction_reproduces_the_plan(self):
        line, _, _, _ = cam.execute(self.robot, self.plan, self.supplies, self.case(), Exact())
        planned, _, _ = fast.load(cam.PLAN)
        t = np.arange(0, 23, 0.05)
        np.testing.assert_allclose(
            line.sample(t), planned.sample(t), atol=1e-5
        )  # stage times are rounded to 1 us

    def test_stops_when_the_ball_is_missing_or_far_away(self):
        _, _, picks, _ = cam.execute(
            self.robot, self.plan, self.supplies, self.case(), Exact(hide=("Red10",))
        )
        self.assertEqual([p["stop"] for p in picks], [None, None, "ball not identified", None])
        moved = self.case(balls={"Red10": np.array([-0.040, 0.0])})
        _, _, picks, _ = cam.execute(self.robot, self.plan, self.supplies, moved, Exact())
        self.assertEqual(picks[2]["stop"], "correction too large")

    def test_correction_ends_before_the_last_descent(self):
        for phase in np.linspace(0, 1 / cam.FPS, 5):
            for a in np.arange(0, math.tau, math.tau / 6):
                error = 0.020 * np.array([math.cos(a), math.sin(a)])
                _, _, picks, _ = cam.execute(
                    self.robot, self.plan, self.supplies, self.case((*error, 0.0), phase=phase), Exact()
                )
                self.assertEqual([p["stop"] for p in picks], [None] * 4)
                self.assertGreater(min(p["spare_s"] for p in picks), 0)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        LIBRARY = Path(sys.argv.pop(1))
    unittest.main()
