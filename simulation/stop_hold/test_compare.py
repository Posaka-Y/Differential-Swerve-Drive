"""Regression cases for calibration (not independent field validation)."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from simulation.stop_hold.compare import (
    ROOT,
    compile_all,
    key,
    metrics,
    scenario,
    simulate,
)


class StopHoldReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = ROOT / "firmware/build"
        directory.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=directory)
        cls.addClassCleanup(tmp.cleanup)
        cls.libs = compile_all(Path(tmp.name))
        data = ROOT / "output/sim-review/stop-sil-20261220/snapshots.json"
        cls.cases = {key(row): row for row in json.loads(data.read_text())}

    def replay(self, name):
        x = self.cases[name]
        p, _ = scenario(x, "nominal")
        return simulate(self.libs, x, p, np.zeros(x["remaining_ms"]))

    def test_event_labels_not_consumed(self):
        name = "075512-1-4"
        x = self.cases[name]
        other = dict(x, event_ms=None, peak_rpm=0, trial="unused")
        p, _ = scenario(other, "nominal")
        runs = simulate(self.libs, other, p, np.zeros(x["remaining_ms"]))
        for k, y in self.replay(name).items():
            np.testing.assert_array_equal(y, runs[k])

    def test_control_and_three_events(self):
        self.assertIsNone(metrics(self.replay("075512-1-2")["A"])["onset"])
        for name, side, sign in [
            ("075512-1-4", 1, -1),
            ("061605-2-2", 2, 1),
            ("065121-3-1", 2, -1),
        ]:
            m = metrics(self.replay(name)["A"])
            self.assertIsNotNone(m["onset"])
            self.assertEqual((m["side"], m["direction"]), (side, sign))
            self.assertLess(abs(m["onset"] - self.cases[name]["event_ms"]), 150)

    def test_candidates_isolated(self):
        r = self.replay("075512-1-4")
        self.assertAlmostEqual(r["D"][198, 6], r["D"][900, 6])
        self.assertLess(abs(r["F"][900, 7]), abs(r["A"][900, 7]))
        self.assertLess(abs(r["E"][900, 2]), abs(r["A"][900, 2]))
        for y in r.values():
            self.assertEqual(metrics(y)["sat"], 0)

    def test_timed_load_sign_and_ramp(self):
        x = self.cases["075512-1-2"]
        p, _ = scenario(x, "nominal")
        noise = np.zeros(x["remaining_ms"])
        base = simulate(self.libs, x, p, noise)
        for mode, expected in [((100, 0), [100, -100]), ((0, -100), [-100, -100])]:
            loaded = simulate(self.libs, x, p, noise, timed_load=(*mode, 300, 500))
            for name, y in loaded.items():
                np.testing.assert_array_equal(y[:301], base[name][:301])
                np.testing.assert_array_equal(y[550, 16:18], np.array(expected) / 2)
                np.testing.assert_array_equal(y[800, 16:18], expected)
        step = simulate(self.libs, x, p, noise, timed_load=(0, 100, 300, 0))
        np.testing.assert_array_equal(step["D"][300, 16:18], [100, 100])
