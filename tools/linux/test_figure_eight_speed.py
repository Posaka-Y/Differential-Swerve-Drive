"""Verify the same closed geometry with both recorded speed caps."""

import unittest
from copy import deepcopy

from figure_eight_speed import crossed_eight, plan
from path_planner import LineSegment, plan_from_dict


class CrossedEightTest(unittest.TestCase):
    def setUp(self):
        self.base = {
            "constraints": {"corner_blend": "g2", "steer_max_dps": 360.0, "omega_max_rad_s": 1.5},
            "follower": {"mode": "on", "curve_slowdown": True},
            "ds_m": 0.01,
        }

    def test_two_tangents_and_closed_heading(self):
        original = deepcopy(self.base)
        for speed in (1.7, 2.0):
            result = plan({"trajectory": self.base}, speed)
            spec = result["trajectory"]
            tr = plan_from_dict(spec)
            self.assertEqual(spec["waypoints"][0], spec["waypoints"][-1])
            self.assertEqual(spec["follower"]["v_cap_mps"], speed)
            self.assertTrue(all(v["yaw_deg"] == 0 for v in spec["waypoints"]))
            self.assertAlmostEqual(tr.bounds()["peak_speed_mps"], speed)
            self.assertLessEqual(tr.bounds()["max_radius_m"], result["max_travel_m"])
            lines = [s for s in tr.path.segments if isinstance(s, LineSegment) and s.s1 - s.s0 > 0.5]
            self.assertEqual(len(lines), 2)
            self.assertLess(lines[0].tx * lines[1].tx, 0.0)
            for line in lines:
                self.assertAlmostEqual(line.s1 - line.s0, 1.991766, places=5)
            self.assertEqual([x["kind"] for x in result["steps"]], ["rest", "trajectory", "rest"])
            self.assertGreater(result["steps"][1]["seconds"], tr.duration_s / 0.65 + 1)
        self.assertEqual(self.base, original)

    def test_rejects_unsupported_variants(self):
        with self.assertRaises(ValueError):
            crossed_eight(3.2, 0.8)
        with self.assertRaises(ValueError):
            plan(self.base, 2.1)
        self.base["follower"]["curve_slowdown"] = False
        with self.assertRaises(ValueError):
            plan(self.base, 1.7)
