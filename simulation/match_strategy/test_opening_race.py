import unittest
from dataclasses import replace

from .encounter import RECORDED, opponents
from .engine import CLEAN, Match
from .experiment import play_case
from .opening_race import choices, clear_run, phase_factors, sensitivity


class OpeningRace(unittest.TestCase):
    def test_time_and_side(self):
        for p in choices():
            red, blue = (clear_run(p, side) for side in (0, 1))
            self.assertEqual((red["lane"], blue["lane"]), (3, 2))
            for k in ("camp_s", "rear_s", "first_s", "points"):
                self.assertAlmostEqual(red[k], blue[k])
            self.assertLess(red["camp_s"], red["rear_s"])
            self.assertLess(red["rear_s"], red["first_s"])
            self.assertEqual(red["extra_first"], not p.straight)

    def test_first_only(self):
        p = next(p for p in choices() if p.name == "bank1_direct")
        g = Match(p, None, 0, 0, CLEAN, True)
        g.play()
        g.board.validate()
        targets = [e for e in g.events if e["kind"] == "target"]
        self.assertFalse(targets[0]["load"])
        self.assertTrue(any(e["load"] for e in targets[1:]))
        self.assertEqual([e["ball"] for e in g.events if e["kind"] == "banked"][:4], [4, 9, 10, 11])
        self.assertGreater(clear_run(p, 0)["refill_s"], 0)

    def test_only_opening_time_changes(self):
        p = next(choices())
        with self.assertRaises(ValueError):
            phase_factors({"events": [0, 1, 2]})
        with self.assertRaises(ValueError):
            phase_factors({"events": [0, 1, 2, 3, 4, 5, 6, 7, 8, float("nan")]})
        changes = phase_factors({"events": list(range(10))})
        changed = replace(p, opening_factors=changes)
        self.assertEqual(len(changes), 8)
        self.assertEqual(p.factors["pickup"], changed.factors["pickup"])
        self.assertEqual(p.factors["release_grip"], changed.factors["release_grip"])
        self.assertAlmostEqual(clear_run(changed, 0)["camp_s"], 6.08875342 + 8 + 1, places=5)

    def test_reference_agrees_with_standard_referee(self):
        p = next(choices())
        rivals = opponents(RECORDED)
        for i in (0, 1, 65, 235, 383):
            a = play_case(p, 7240000, i, rivals)
            b = sensitivity(7240000, i, rivals, p, ())
            self.assertEqual(b, {key: a[key] for key in b})
