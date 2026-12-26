"""Cross-check the gate, retiming and alternate tactics without an Isaac installation."""

import math
import unittest
from dataclasses import replace

from .calibrated import RIVALS
from .counter import DIRECT, QUICK
from .engine import CLEAN, Action, Match
from .evidence import retime
from .experiment import CONDITIONS, case, play_case, solo, summary
from .gate import drill, time_curve
from .geometry import OPENING, STOWED, lane, rotate, transform
from .planner import PROFILES, Policy, column_pose

WALK = Policy("points", 4, "endgame", "clock", True, 2, near=True, recorded="recorded", supplies=QUICK)
STAGE = replace(WALK, extra=2, stage_wait=16)


class Retiming(unittest.TestCase):
    def test_direction_speed_and_overlapping_axes(self):
        parts = {
            "fall": [(OPENING["seconds"], 0.0, 0.0, 0.0)],
            "pickup": [(0.1, 0.1, 0.12, 0.0), (0.1, -0.1, 0.0, 0.0)],
            "raise": [(0.1, 0.1, 0.0, 0.0)],
            "lower": [(0.1, -0.1, 0.0, 0.0)],
        }
        result = retime(parts, 100, 200, 50, 100, 60)
        # pickup spends max(1 s Z, 2 s R) + .5 s Z, then 2 s up and 1 s down.
        self.assertAlmostEqual(result["total_s"], OPENING["seconds"] + 5.5)
        self.assertEqual(result["factors"]["pickup"], 12.5)

    def test_speed_modes_are_mutually_exclusive(self):
        for change in (
            {"cap35": True},
            {"pace": 0.75},
            {"slow": True},
            {"turn": False},
            {"recorded": "unknown"},
            {"stage_wait": 21},
            {"stage_wait": math.nan},
            {"bank": 2},
        ):
            with self.assertRaises(ValueError):
                replace(WALK, **change)

    def test_score_plan_preserves_the_opening_and_credits(self):
        for side in (0, 1):
            game = Match(WALK, None, 2, side, CLEAN, True)
            result = game.play()
            me = result["players"][side]
            self.assertFalse(result["early"])
            self.assertEqual(me["abcd"], [5, 5, 80, 10])
            self.assertEqual((me["bank"], me["lifts"]), (4, 4))
            self.assertEqual(
                [e["lane"] + 1 for e in game.events if e["kind"] == "placed"],
                [3, 4, 2, 1] if not side else [2, 1, 3, 4],
            )
            t = next(a["end"] for a in game.moves[side] if a["name"] == "camp_settle")
            self.assertAlmostEqual(t, PROFILES["recorded"]["opening_s"], places=3)
            self.assertLess(game.moves[side][-1]["end"], 174)
        v3 = replace(WALK, recorded="", near=False, cap35=True, bank=2)
        self.assertEqual(solo(v3)["score"], 55)

    def test_arrival_on_scheduled_tick_does_not_change_the_gate(self):
        from .geometry import sample
        from .planner import NEAR, transit

        a = (1.421, 3.015, 70.739)
        goal = NEAR[12]
        duration, path = transit(a, goal)
        for start in [0.0, 23.82, 23.822, 40.22, 54.756, 101.662]:
            leg = Action("pickup", duration, path, at=start)
            self.assertEqual(leg.fraction(leg.end), 1.0)
            self.assertEqual(sample(path, leg.fraction(leg.end)), goal)
            self.assertLess(leg.fraction(leg.end - 0.001), 1.0)

    def test_end_plant_shortcut_and_timeout(self):
        early = solo(DIRECT)
        classic = solo(replace(DIRECT, near=False))
        self.assertTrue(early["possession"])
        self.assertAlmostEqual(early["time"], 156.3663, places=3)
        self.assertGreater(classic["time"] - early["time"], 13.6)
        self.assertFalse(solo(replace(DIRECT, recorded="recorded"))["possession"])
        self.assertTrue(solo(replace(DIRECT, rim_delay=6.3))["possession"])
        self.assertFalse(solo(replace(DIRECT, rim_delay=6.4))["possession"])

    def test_missed_opening_disables_short_approach(self):
        fault = replace(CLEAN, forced=((0, "drop", 1),))
        g = Match(replace(DIRECT, retries=0), None, 2, 0, fault, True)
        g.play()
        self.assertIn("long_route", g.players[0].events)
        approach = next(a for a in g.moves[0] if a["name"] == "supply_approach")
        self.assertLess(math.dist(approach["path"][-1][1:3], column_pose(12)[:2]), 1e-9)


class Tactics(unittest.TestCase):
    def test_waiting_stays_outside_until_clear(self):
        for index in [18, 515]:
            seed, s, rival, level = case(4320000, index, RIVALS)
            g = Match(STAGE, rival, seed, s, CONDITIONS[level], True)
            g.play()
            holds = [a for a in g.moves[s] if a["name"] == "outside"]
            self.assertTrue(holds)
            for a in holds:
                pose = rotate(s, a["path"][0][1:])
                self.assertLess(max(x for x, y in transform(pose, STOWED)), lane(s, a["i"])["mouth"])
                self.assertTrue(
                    all(st["teams"][s]["lane"] is None for st in g.frames if a["t"] <= st["t"] < a["end"])
                )
            self.assertLessEqual(sum(a["end"] - a["t"] for a in holds), 16.0001)

    def test_same_seed_both_advantage_and_cost_of_waiting(self):
        for k, after, before in [(18, (60, 35), (35, 60)), (515, (55, 60), (60, 35))]:
            for action, expect in [(STAGE, after), (replace(STAGE, stage_wait=0), before)]:
                v = play_case(action, 4320000, k, RIVALS)
                self.assertEqual((v["points"], v["against"]), expect)

    def test_clean_gate_and_censoring(self):
        for s in (0, 1):
            lift, place, bonus = drill(STAGE, True, s, 0, CLEAN)
            self.assertAlmostEqual(lift, 4.129, places=3)
            self.assertAlmostEqual(place, 12.385, places=3)
            self.assertAlmostEqual(bonus, 16.832, places=3)
        curve = time_curve([1.0, 2.0, 3.0, None])
        self.assertEqual(curve["by_seconds"][:4], [0, 1, 2, 3])
        self.assertEqual(curve["half_s"], 2.0)
        self.assertIsNone(curve["eight_in_ten_s"])
        self.assertEqual(curve["attempts"], 4)

    def test_symmetric_rounds_and_no_duplicate_credits(self):
        rows = [play_case(STAGE, 4320000, k, RIVALS) for k in range(48)]
        self.assertEqual(len({(r["opponent"], r["side"], r["level"]) for r in rows}), 48)
        self.assertTrue(all(r["lifts"] <= r["bank"] for r in rows))
        m = summary(rows)
        self.assertEqual(m["n"], m["wins"] + m["losses"] + m["judge"])


if __name__ == "__main__":
    unittest.main()
