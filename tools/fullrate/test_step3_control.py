"""Offline only. Requires the CMake step3_plant target."""

import unittest

import numpy as np

from tools.fullrate.step3_control import clearance, run, timber


class Step3Test(unittest.TestCase):
    def test_width_and_translation_are_distinct(self):
        x = np.array([3.5])
        y = np.array([2.481])
        self.assertAlmostEqual(clearance(x, y, "nominal")[0], 0.081)
        self.assertAlmostEqual(clearance(x, y, "wide")[0], 0.096)
        self.assertAlmostEqual(clearance(x, y, "shift")[0], 0.066)
        self.assertAlmostEqual(clearance(x, y, "narrow")[0], 0.066)
        bottom, top = timber(np.array([1.962, 5.038]), "skew")
        np.testing.assert_allclose(top - bottom, 0.962)
        self.assertAlmostEqual(bottom[1] - bottom[0], 0.030)

    def test_nominal_and_deformed(self):
        a = run("blue", 1.5, "nominal", "B", 40)
        b = run("blue", 1.5, "narrow", "B", 40)
        self.assertEqual(a["result"], "complete")
        self.assertLess(b["timber_mm"], a["timber_mm"])
        # Home is checked separately; completing a run does not clear the side wall.
        self.assertLess(a["return_wall_mm"], 386)
        self.assertLess(a["peak_mm"], 60)

    def test_guards_use_present_pose(self):
        a = run("blue", 1.5, "nominal", "E", 40, "weak-braking")
        self.assertNotEqual(a["result"], "complete")
        self.assertIsNone(a["final_mm"])
        self.assertGreaterEqual(max(a["guard_mm"], a["peak_mm"]), 60)

    def test_unknown_horizon(self):
        with self.assertRaises(ValueError):
            run("blue", 1.5, "nominal", "B", 21)
