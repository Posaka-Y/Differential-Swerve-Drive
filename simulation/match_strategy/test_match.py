"""Offline checks, including the deadline, shared front, and blue mappings."""

import math
import unittest
from dataclasses import replace

from .engine import CLEAN, Match
from .experiment import HOLDOUT, TRAIN, compare, play_case
from .geometry import (
    COURSE,
    LANES,
    MID,
    OPENING,
    START,
    audit,
    clearance,
    project_gap,
    rotate,
    setup_gap,
)
from .planner import BARE, BASE, OPPONENTS, Policy
from .rules import END, JUDGE, Board


class Referee(unittest.TestCase):
    def setUp(self):
        self.b = Board([{i: (1, 2) for i in range(1, 16)} for _ in range(2)])
        self.red, self.blue = self.b.teams

    def bank(self, side, ball):
        me = self.b.teams[side]
        me.catch(ball)
        me.bank()

    def place(self, side, i):
        me = self.b.teams[side]
        me.in_lane = i
        f = self.b.fronts[i]
        f.contacts.add(side)
        self.b.lift(side, i)
        self.b.land(side, i, (4.838 if not side else 2.162, LANES[i]["y"]))
        f.contacts.remove(side)

    def test_one_supply_one_credit(self):
        self.red.catch(1)
        with self.assertRaises(ValueError):
            self.red.catch(2)
        self.assertEqual(self.red.credit, 0)
        self.red.bank()
        self.place(0, 0)
        self.assertEqual(self.b.score(0).total, 30)
        with self.assertRaises(ValueError):
            self.place(0, 1)
        self.assertEqual(self.red.lifts, 1)
        self.b.validate()

    def test_touch_and_camp_are_capped(self):
        for n in range(1, 5):
            self.bank(0, n)
        self.assertEqual(self.b.score(0).total, 10)
        self.assertEqual(self.red.credit, 4)
        self.red.catch(6)
        self.red.drop((1.0, 1.0))
        self.assertEqual(self.red.credit, 4)
        self.b.validate()

    def test_no_deposit_at_center_or_partial_head(self):
        self.red.in_lane = 1
        self.red.catch(2)
        self.b.fronts[1].pos = (4.75, 4.443)
        with self.assertRaises(ValueError):
            self.b.deposit(0, 1)
        self.assertEqual(self.red.held, 2)
        self.b.fronts[1].pos = (4.838, 4.443)
        self.b.deposit(0, 1)
        with self.assertRaises(ValueError):
            self.b.deposit(0, 1)
        self.b.validate()

    def test_score_transfer_at_lift_not_touch(self):
        self.bank(0, 1)
        self.bank(1, 1)
        self.place(0, 0)
        self.red.catch(2)
        self.b.deposit(0, 0)
        f = self.b.fronts[0]
        self.assertEqual(self.b.score(0).total, 35)
        f.contacts.add(0)
        self.assertEqual(self.b.score(0).total, 10)
        f.contacts.remove(0)
        f.contacts.add(1)
        self.blue.in_lane = 0
        self.assertEqual(self.b.score(0).total, 35)
        self.b.lift(1, 0)
        self.assertEqual(self.b.score(0).total, 10)
        self.b.land(1, 0, (2.162, 6.405))
        self.assertEqual(self.b.score(1).total, 10)
        f.contacts.remove(1)
        self.assertEqual(self.b.score(1).total, 30)
        self.assertEqual(f.balls, [(0, 2)])
        self.b.validate()

    def test_possession_needs_exit_and_all_four_distinct_baskets(self):
        self.red.in_head = True
        for i in range(4):
            self.bank(0, i + 1)
            self.place(0, i)
            self.red.catch(5 + i)
            if i == 3:
                self.red.in_head = False
                self.assertFalse(self.b.possession(0))
                self.red.in_head = True
            self.b.deposit(0, i)
        self.assertFalse(self.b.possession(0))
        self.red.in_head = False
        self.assertTrue(self.b.possession(0))
        self.assertEqual(self.b.score(0).total, 110)
        self.bank(1, 1)
        self.blue.in_lane = 3
        self.b.fronts[3].contacts.add(1)
        self.assertTrue(self.b.possession(0))
        self.b.lift(1, 3)
        self.assertFalse(self.b.possession(0))
        self.b.validate()

    def test_fouls_score_and_judge(self):
        self.assertEqual(self.b.winner(), JUDGE)
        self.red.fouls = 1
        self.assertEqual(self.b.score(1).total, 5)
        self.assertEqual(self.b.winner(), 1)
        self.red.touched = True
        self.assertEqual(self.b.winner(), 0)

    def test_no_landing_outside_lane_or_second_lift(self):
        self.bank(0, 1)
        self.bank(0, 2)
        self.b.fronts[1].contacts.add(0)
        self.red.in_lane = 1
        self.b.lift(0, 1)
        with self.assertRaises(ValueError):
            self.place(0, 2)
        with self.assertRaises(ValueError):
            self.b.land(0, 1, (4.9, 6.0))
        self.assertEqual(self.red.credit, 1)


class Geometry(unittest.TestCase):
    def test_full_cad_start(self):
        self.assertAlmostEqual(setup_gap(START), 0.008355, places=5)
        self.assertLess(setup_gap((0.388, MID, 90.0), "chassis"), -0.0049)
        self.assertLess(setup_gap((0.388, MID, 90.0), "stowed"), -0.029)
        self.assertLess(COURSE["setup"]["height_m"], 0.7)

    def test_swept_gap(self):
        self.assertEqual(clearance((1.40, 3.4, 0.0), (5.6, 3.4, 0.0)), 0)
        for row in audit()["lanes"]:
            self.assertAlmostEqual(row["centered_mm"], 139.201, places=2)
            self.assertGreater(row["dock_mm"], 45.0)
            self.assertLess(row["dock_mm"], 46.0)
            self.assertAlmostEqual(row["circle_mm"], 81.0, places=3)

    def test_polygon_distance(self):
        sq = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
        self.assertEqual(project_gap(sq, (0.25, 0.25, 0.5, 0.5)), 0.0)
        self.assertEqual(project_gap(sq, (1.0, 0.0, 2.0, 1.0)), 0.0)
        self.assertAlmostEqual(project_gap(sq, (2.0, 2.0, 3.0, 3.0)), math.sqrt(2))
        self.assertEqual(project_gap(sq, (0.5, -0.25, 0.6, 2.0)), 0.0)

    def test_half_turn(self):
        p = (0.407, 3.466, 90.0)
        x, y, a = rotate(1, rotate(1, p))
        self.assertAlmostEqual(x, p[0])
        self.assertAlmostEqual(y, p[1])
        self.assertAlmostEqual(math.remainder(a - p[2], 360), 0)


class Trials(unittest.TestCase):
    def test_camera_case_and_possession(self):
        for s in (0, 1):
            g = Match(
                replace(BASE, turn=True, order=(3, 1, 2, 4), supplies=(12, 13, 8, 14, 15)),
                None,
                1,
                s,
                CLEAN,
                True,
            )
            result = g.play()
            self.assertTrue(result["early"])
            self.assertEqual(result["winner"], s)
            self.assertAlmostEqual(result["time"], 170.0084, places=3)
            self.assertEqual(result["players"][s]["points"], 110)
            releases = [round(e["t"], 3) for e in g.events if e["kind"] == "camp_release"]
            self.assertEqual(releases, [11.65, 15.432, 19.194, 22.822])
            self.assertAlmostEqual(
                next(a["end"] for a in g.moves[s] if a["name"] == "camp_settle"), OPENING["seconds"]
            )
            path = [e["lane"] + 1 for e in g.events if e["kind"] == "filled"]
            self.assertEqual(path, [3, 1, 2, 4] if not s else [2, 4, 3, 1])

    def test_interrupt_no_restart(self):
        n = replace(CLEAN, stuck=1.0)
        g = Match(replace(BARE, recover=False), None, 1, 0, n, True)
        r = g.play()
        self.assertEqual(r["players"][0]["finish"], "stuck")
        self.assertEqual(g.moves[0][-1]["name"], "progress_check")
        self.assertEqual(r["players"][0]["lifts"], 0)
        self.assertEqual(r["time"], END)

    def test_bound_retries(self):
        for channel in ("drop", "deflect", "occlusion"):
            grade = replace(CLEAN, **{channel: 1.0})
            row = Match(BASE, None, 4, 0, grade, True).play()["players"][0]
            self.assertEqual(row["bank"], 0)
            self.assertEqual(row["events"]["skip_ball"], 4)
            self.assertNotIn("lift", row["events"])

    def test_single_drop_and_camera_gap(self):
        g = Match(BARE, None, 1, 0, replace(CLEAN, forced=((0, "drop", 1), (0, "occlusion", 4))), True)
        me = g.play()["players"][0]
        self.assertEqual(me["events"]["dropped"], 1)
        self.assertEqual(me["events"]["occluded"], 1)
        self.assertEqual(me["bank"], 4)

    def test_both_contest_same_lane(self):
        g = Match(BARE, replace(BARE, first=2), 5, 0, CLEAN, True)
        r = g.play()
        exits = [e for e in g.events if e["kind"] == "forced_exit"]
        self.assertTrue(exits)
        for e in exits:
            nxt = next(a for a in g.moves[e["s"]] if a["t"] >= e["t"] and a["duration"] > 0)
            self.assertEqual(nxt["name"], "yield")
        self.assertLessEqual(r["time"], END)

    def test_paired_repeatable_and_reject_mismatch(self):
        a = [play_case(BASE, HOLDOUT, i) for i in range(6)]
        b = [play_case(BASE, HOLDOUT, i) for i in range(6)]
        self.assertEqual(a, b)
        self.assertEqual(compare(a, b)["same"], len(a))
        with self.assertRaises(ValueError):
            compare(a, b[::-1])

    def test_every_event_conserves_supplies_and_respects_cutoff(self):
        for j in range(40):
            g = Match(
                Policy("counter", extra=2, priority="swing"),
                OPPONENTS[j % len(OPPONENTS)],
                TRAIN + j,
                j % 2,
                trace=True,
            )
            r = g.play()
            for p, moves in zip(r["players"], g.moves):
                self.assertLessEqual(p["lifts"], p["bank"])
                self.assertTrue(all(a["end"] <= END for a in moves))
                self.assertEqual(p["points"], sum(p["abcd"]))
            self.assertEqual(g.frames[-1]["t"], r["time"])


if __name__ == "__main__":
    unittest.main()
