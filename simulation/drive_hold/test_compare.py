"""Smoke test the closed loop without recorded trials."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from simulation.drive_hold.compare import (
    PLANTS,
    ROOT,
    build,
    quantization,
    simulate,
    step_checks,
)


class DriveHold(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / "firmware/build"
        path.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=path)
        cls.addClassCleanup(tmp.cleanup)
        cls.app = build(Path(tmp.name))

    def test_no_phantom_release(self):
        self.assertEqual(len(step_checks(self.app)), 18)

    def test_sensor_boundary(self):
        trials = quantization(self.app)
        self.assertEqual(len(trials), 27)
        self.assertTrue(any(case["results"]["A"]["jumps"] > 0 for case in trials))
        for t in trials:
            self.assertEqual(t["results"]["A"], t["results"]["C"])
            self.assertEqual(t["results"]["B"]["jumps"], 0)

    def test_reverse_both_directions(self):
        for sign in [-1, 1]:
            ref = np.zeros((2000, 5), np.int32)
            ref[100:650, 3] = 30000 * sign
            ref[1300:1800, 3] = -30000 * sign
            runs = simulate(self.app, 2, ref, PLANTS["medium"], np.zeros(10000))
            np.testing.assert_array_equal(runs["A"][:6500], runs["C"][:6500])
            release = runs["C"][:, 7]
            self.assertGreater(np.max(-sign * release), 0)
            self.assertTrue(np.all(abs(release) <= 4.001))
            self.assertFalse(release[6700:].any())
