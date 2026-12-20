import math
import tempfile
import unittest
from pathlib import Path

from dsd_ros2.trial_scenarios import load_scenario

PRESETS = Path(__file__).resolve().parents[1] / "config/trials"


class Scenarios(unittest.TestCase):
    def test_presets(self):
        for name in ("hold", "roundtrip_30rpm", "rpm_sweep", "rotation", "figure8"):
            plan = load_scenario(PRESETS / (name+".yaml"))
            self.assertGreater(plan.duration, 1.)
            for t in (0, plan.duration):
                ref = plan.sample(t)
                self.assertAlmostEqual(abs(ref.position) + abs(ref.velocity) + abs(ref.yaw), 0.)
            self.assertFalse(plan.evaluate(0, .1, 0)["quality_ok"])
            self.assertFalse(plan.evaluate(0, .1, 0)["safety_fault"])
            self.assertTrue(plan.evaluate(0, .5, 0)["safety_fault"])

    def test_runtime_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "custom.yaml"
            for n in (1, 3):
                path.write_text(f"scenario: roundtrip\nrepeats: {n}\nspeed_mps: 0.1\n")
                self.assertEqual(len(load_scenario(path).legs), n*2)

    def test_invalid(self):
        for bad in (0, -1, math.nan, math.inf, True):
            with self.assertRaises(ValueError):
                load_scenario(dict(scenario="roundtrip", rpm=bad))
