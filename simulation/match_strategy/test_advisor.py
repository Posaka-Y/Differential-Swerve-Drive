"""Regression checks for the timing evidence and endgame recommendations."""

import json
import unittest
from pathlib import Path

from .advisor import POLICY, STARTS, additional_time
from .engine import CLEAN
from .gate import drill
from .geometry import LANES
from .planner import LAST_DROP

OUT = Path(__file__).resolve().parents[2] / "output/sim-review/match-20261226"


class AdvisoryTiming(unittest.TestCase):
    def test_timing_budget_is_in_seconds_and_covers_the_drill(self):
        note = json.loads((OUT / "advisor-times.json").read_text())
        self.assertEqual(note["shift"], additional_time())
        self.assertEqual(note["seed"] + 100000, note["validation_seed"])
        self.assertEqual(STARTS[0], LAST_DROP)
        self.assertEqual(len(note["rows"]), 40)
        seen = set()
        for row in note["rows"]:
            s, idx, r = row["start"], row["target"] - 1, row["retake"]
            seen.add((s, idx, r))
            attempts = []
            for side in (0, 1):
                t = drill(
                    POLICY, r, side, 0, CLEAN, index=3 - idx if side else idx, start=STARTS[s], held=False
                )
                self.assertIsNone(t[2])
                self.assertLess(t[0], t[1])
                attempts.append(t[1])
            self.assertAlmostEqual(*attempts)
            self.assertLessEqual(attempts[0], row["seconds"])
            self.assertEqual(note["budget"][int(r)][s][idx], row["seconds"])
            if r:
                self.assertEqual(note["retake_lift"][s][idx], row["raised_s"])
                self.assertEqual(note["early_lift"][s][idx], row["early_lift_s"])
                self.assertLessEqual(row["early_lift_s"], row["raised_s"])
                self.assertLess(row["raised_s"], row["seconds"])
            self.assertLessEqual(row["validation_within"], row["validation_completions"])
        self.assertEqual(len(seen), 40)

    def test_history_original_drill_remains_loaded(self):
        baseline = drill(POLICY, False, 0, 42, CLEAN)
        empty = drill(POLICY, False, 0, 42, CLEAN, start=LANES[2]["stage"], index=2, held=False)
        self.assertIsNotNone(baseline[2])
        self.assertEqual(empty[:2], baseline[:2])

    def test_lift_budget_includes_the_vertical_stroke(self):
        begin = drill(POLICY, True, 0, 42, CLEAN, held=False)
        raised = drill(POLICY, True, 0, 42, CLEAN, held=False, raised=True)
        self.assertAlmostEqual(raised[0] - begin[0], 0.75)
        self.assertEqual(begin[1:], raised[1:])

    def test_pairing_and_late_choices(self):
        groups = json.loads((OUT / "advisor-games.json").read_text())
        for block in groups.values():
            for name, row in block["results"].items():
                self.assertEqual(row["wins"] + row["judge"] + row["losses"], row["n"])
                self.assertEqual(sum(block["conservative_outcomes"][name].values()), row["n"])
                if name == "advisor":
                    continue
                for key in ("advisor_minus", "conservative_advisor_minus"):
                    d = block[key][name]
                    self.assertEqual(sum(d[k] for k in ("better", "worse", "same")), row["n"])


if __name__ == "__main__":
    unittest.main()
