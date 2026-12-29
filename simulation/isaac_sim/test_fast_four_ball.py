"""python test_fast_four_ball.py LIBRARY  (host build of upper_arm_path)"""

import math
import sys
import unittest
from pathlib import Path

import fast_four_ball as fast
import numpy as np

LIBRARY = Path(__file__).parents[2] / "tmp/upper-path/host/libupper_arm_path.so"


class Profiles(unittest.TestCase):
    def test_reaches_target_within_limits(self):
        for axis in range(6):
            v, a, d = fast.LIMITS[fast.AXES[axis]]
            for distance in (0.003, -0.2, 1.5):
                end = fast.duration(axis, distance)
                t = np.linspace(0, end, 4001)
                s = fast.travel(axis, distance, t)
                speed = np.gradient(s, t)
                self.assertAlmostEqual(s[-1], distance, places=9)
                self.assertLessEqual(np.abs(speed).max(), v * 1.001)
                self.assertLessEqual(np.abs(np.diff(speed) / np.diff(t)).max(), max(a, d) * 1.02)
                self.assertTrue(np.all(np.diff(s) * math.copysign(1, distance) >= -1e-12))

    def test_rejects_overlap_on_one_axis(self):
        line = fast.Timeline(np.zeros(6))
        end = line.move(fast.X, 1.0, 0.0)
        with self.assertRaises(ValueError):
            line.move(fast.X, 0.0, end - 0.1)


class Plan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.robot = fast.Robot(LIBRARY)
        cls.line, cls.events, cls.data = fast.load(fast.HERE / "fast_four_ball_plan.json")
        cls.balls = {
            k: v
            for k, v in cls.robot.field.supplies.items()
            if k.startswith("Red") and k not in fast.PUSHED
        }

    def test_order_and_rule_envelope(self):
        self.assertEqual([e["ball"] for e in self.events if e["kind"] == "release"], list(fast.TARGETS))
        result = fast.audit(self.robot, self.line, self.events, lambda t: self.balls, self.events[-1]["t"])
        self.assertTrue(result["collision_free"], result["failures"])
        self.assertTrue(result["rule_7_4"] and result["rule_7_5"])

    def test_every_reachable_posture_meets_match_limit(self):
        low, high = self.robot.body.limits[:3].T
        worst = max(
            self.robot.envelope(np.array([th, high[1], r]))[1]
            for th in np.linspace(low[0], high[0], 46)
            for r in np.linspace(low[2], high[2], 5)
        )
        self.assertLess(worst, fast.MATCH_LIMIT)

    def test_audit_detects_ball_in_the_way(self):
        balls = dict(self.balls, Red01=np.array([1.2, 2.55, 0.0325]))
        moved = {k: v for k, v in balls.items()}
        end = next(e["t"] for e in self.events if e["kind"] == "catch")
        start = next(e["t"] for e in self.events if e["kind"] == "push_end")
        bad = self.robot.check(self.line, start, end, np.array(list(moved.values())), False)
        self.assertIsNotNone(bad)

    def test_old_carry_posture_exceeds_start_box(self):
        self.assertGreater(
            self.robot.envelope(np.array([math.radians(-200), 0.199999, 0.18]), held=False)[1],
            fast.START_LIMIT,
        )

    def test_release_points_leave_rim_margin(self):
        for event in self.events:
            if event["kind"] != "release":
                continue
            q = self.line.sample([event["t"]])[0]
            c, s = math.cos(q[2]), math.sin(q[2])
            tip = np.array([[c, -s], [s, c]]) @ self.robot.tip(q[3:])[:2] + q[:2]
            self.assertLess(
                np.linalg.norm(tip - self.robot.camp[:2]) + self.robot.radius, self.robot.rim - 0.030
            )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        LIBRARY = Path(sys.argv.pop(1))
    unittest.main()
