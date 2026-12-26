"""Regression coverage for the difference between landing, release, withdrawal, exit."""

import unittest
from dataclasses import replace

from .calibrated import RIVALS
from .encounter import CUES
from .engine import CLEAN, Match
from .experiment import play_case
from .geometry import LANES
from .planner import BASE, Policy
from .test_campaign import STAGE


class Encounter(unittest.TestCase):
    def test_every_policy_rejects_carried_front_even_at_home(self):
        game = Match(BASE, BASE, 0, noise=CLEAN)
        board = game.board
        f = board.fronts[2]
        l = board.teams[1]
        l.in_lane = 2
        l.in_head = True
        l.catch(4)
        l.bank()
        f.contacts.add(1)
        board.lift(1, 2)
        f.pos = (2.162, LANES[2]["y"])

        def available():
            return [cue for cue in CUES if replace(STAGE, retake_when=cue).can_approach(board, 0, 2)]

        self.assertEqual(available(), [])
        board.land(1, 2, f.pos)
        self.assertEqual(available(), ["ground"])
        f.contacts.clear()
        self.assertEqual(available(), ["release", "ground"])
        l.withdrawing = True
        self.assertEqual(available(), ["withdraw", "release", "ground"])
        l.in_lane = None
        self.assertEqual(available(), list(CUES))
        self.assertFalse(replace(STAGE, retake=False).can_approach(board, 0, 2))

    def test_early_lift_cannot_restart_or_cut_short_an_exit(self):
        old = play_case(STAGE, 4320000, 190, RIVALS)
        early, trace = play_case(
            STAGE, 4320000, 190, tuple(replace(p, retake_when="ground") for p in RIVALS), trace=True
        )
        self.assertEqual((old["points"], old["against"]), (35, 30))
        self.assertEqual((early["points"], early["against"]), (10, 55))
        e = next(x for x in trace["events"] if x["kind"] == "early_lift")
        self.assertEqual((e["s"], e["lane"]), (1, 2))
        exit_action = next(a for a in trace["actions"][0] if a["t"] <= e["t"] < a["end"])
        self.assertEqual(exit_action["name"], "exit")
        self.assertAlmostEqual(exit_action["end"] - exit_action["t"], exit_action["duration"])
        move = next(a for a in trace["actions"][1] if a["t"] > e["t"] and a["name"] == "transport")
        self.assertGreaterEqual(move["t"], exit_action["end"])

    def test_no_lift_during_additional_supply_release(self):
        rivals = tuple(replace(p, retake_when="ground", stage_wait=16) for p in RIVALS)
        count = waits = 0
        for i in range(144):
            _, trace = play_case(replace(STAGE, retake_when="ground"), 5300000, i, rivals, trace=True)
            waits += sum(a["name"] == "wait_release" for seq in trace["actions"] for a in seq)
            for event in trace["events"]:
                if event["kind"] != "early_lift":
                    continue
                count += 1
                for a in trace["actions"][1 - event["s"]]:
                    if a["t"] < event["t"] < a["end"]:
                        self.assertNotIn(
                            a["name"],
                            ["over_front", "front_settle", "retract_front", "release_grip", "lower"],
                        )
        self.assertGreater(count, 0)
        self.assertGreater(waits, 0)

    def test_three_filled_does_not_override_missing_time(self):
        g = Match(STAGE, None, 0, noise=CLEAN)
        b = g.board
        me = b.teams[0]
        for k in range(4):
            me.catch((4, 9, 10, 11)[k])
            me.bank()
        for i, ball in enumerate((12, 13, 8)):
            f = b.fronts[i]
            me.in_lane = i
            f.contacts.add(0)
            b.lift(0, i)
            b.land(0, i, (4.838, LANES[i]["y"]))
            f.contacts.clear()
            me.catch(ball)
            b.deposit(0, i)
        me.in_lane = None
        p = Policy("finish", priority="endgame", load="clock", turn=True)
        start = tuple(LANES[1]["exit"])
        self.assertEqual(p.choose(b, 0, start, 25, set()), (3, False))
        self.assertEqual(p.choose(b, 0, start, 55, set()), (3, True))
        b.validate()

    def test_cue_config_is_bounded(self):
        for kwargs in ({"confirmation_s": -1}, {"confirmation_s": float("nan")}, {"retake_when": "assumed"}):
            with self.assertRaises(ValueError):
                replace(BASE, **kwargs)
