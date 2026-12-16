"""Paired real-world scoring must keep interruptions and return errors visible."""

import unittest

from tools.localization.crossing_pair import ORDER, compare, plan


class PairTest(unittest.TestCase):
    def test_only_position_gain_changes(self):
        for v in (1.7, 2.0):
            a, b = plan(v, "A"), plan(v, "B")
            self.assertEqual(b["trajectory"]["follower"]["kp_xy"], 3.0)
            b["trajectory"]["follower"]["kp_xy"] = 2.0
            self.assertEqual(a, b)
        with self.assertRaises(ValueError):
            plan(2.1, "B")

    def test_do_not_average_away_a_failure(self):
        data = {
            name: {
                "profile_done": True,
                "status": "settled",
                "exit_lead_mm": 91.0,
                "f405_max_error_mm": 96.0,
                "lidar_end_mm": 17.0,
                "meets_all": True,
            }
            for name in ORDER
        }
        for name in ("B1", "B2", "B3"):
            data[name].update(exit_lead_mm=70.0, f405_max_error_mm=85.0)
        self.assertEqual(compare(data)["decision"], "consistent_in_this_set")
        data["B2"]["meets_all"] = False
        self.assertEqual(compare(data)["decision"], "review_only")
        data["B2"] = {"profile_done": False, "status": "interrupted", "meets_all": False}
        self.assertEqual(compare(data)["decision"], "incomplete")
        del data["B2"]
        with self.assertRaises(ValueError):
            compare(data)
