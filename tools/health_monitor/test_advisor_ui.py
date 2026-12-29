"""Use the portable UI itself for the strategy checks."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


class AdvisoryUI(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "requires node")
    def test_basket_input(self):
        subprocess.run(["node", str(HERE / "test_basket_input.cjs")], check=True, timeout=25)

    @unittest.skipUnless(shutil.which("node"), "requires node")
    def test_strategy(self):
        subprocess.run(["node", str(HERE / "test_lane_advisor.cjs")], check=True, timeout=25)
        public = HERE.parents[1] / "output/sim-review/match-20261226"
        self.assertEqual((public / "opponent.html").read_bytes(), (HERE / "opponent.html").read_bytes())
        d = json.loads((public / "advisor-times.json").read_text())
        self.assertEqual(len(d["rows"]), 40)
        for r in d["rows"]:
            self.assertEqual(d["budget"][int(r["retake"])][r["start"]][r["target"] - 1], r["seconds"])


if __name__ == "__main__":
    unittest.main()
