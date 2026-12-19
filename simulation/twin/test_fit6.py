import itertools
import json
import unittest
from pathlib import Path

import numpy as np

from . import fit6


class FitTest(unittest.TestCase):
    def test_bounds(self):
        for x in itertools.product(*zip(fit6.LOW, fit6.HIGH, strict=True)):
            lane = fit6.lab.lane(fit6.candidate(x), 0)
            self.assertTrue(lane["round_treads"])
            self.assertEqual(lane["params"]["lag_ms"], 3.77)
            self.assertEqual(lane["params"]["torque_scale"], 1.0)

    def test_frozen(self):
        model = json.loads(
            (Path(__file__).parent / "models/straight-v1/params.json").read_text()
        )
        self.assertEqual(
            fit6.lab.lane(model, 0), fit6.lab.lane(fit6.candidate([1.4, 0.5, 1, 1]), 0)
        )

    def test_loss(self):
        target = dict.fromkeys(fit6.score.PHASE_LIMITS, 0.0)
        sim = target.copy()
        for key in ("jitter_rpm", "band0_2_rpm", "band2_10_rpm", "band10_25_rpm"):
            sim[key] = 999.0
        self.assertEqual(fit6.loss(target, sim), 0.0)
        sim["start51_ms"] = 100.0
        self.assertAlmostEqual(fit6.loss(target, sim), 1 / 9)
        sim["cruise_raw"] = np.nan
        self.assertEqual(fit6.loss(target, sim), np.inf)
