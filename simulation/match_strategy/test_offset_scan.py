"""Synthetic observations, kept optional for the standard-library match runner."""

from __future__ import annotations

import importlib.util
import unittest


@unittest.skipUnless(
    importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),
    "requires optical test dependencies",
)
class OpticalChecks(unittest.TestCase):
    def test_register_needs_observable_timber(self):
        import math

        import numpy as np

        from .offset_scan import LANES, register, timber

        g = LANES[1]
        estimate = (g["stage"][0] - 0.16, g["y"], 0.0)
        actual = (estimate[0] - 0.006, estimate[1] + 0.003, math.radians(0.35))
        scan, _ = timber(actual)
        result = register(scan * 1.02, estimate)
        self.assertIsNotNone(result)
        pose, scale = result
        self.assertLess(math.dist(pose[:2], actual[:2]), 0.001)
        self.assertAlmostEqual(scale, 1 / 1.02, places=4)
        self.assertIsNone(register(np.full_like(scan, np.nan), estimate))

    def test_static_cue_uses_observations(self):
        from .offset_scan import one_case

        for side in (0, 1):
            for y in (-300, 300):
                m = one_case((side, 1, 0, y, 6410007, 0.02, "plus2"))
                self.assertLess(m["results"]["settled"]["error"], 5.0)
                self.assertEqual(m["results"]["settled_static"]["status"], "pass")

    def test_rim_not_granted_for_an_empty_or_changing_scene(self):
        from .offset_scan import one_case

        for profile in ("empty", "moving_x", "moving_y", "moving_x_small", "moving_y_small"):
            r = one_case((0, 1, 0, 0, 6410050, 0.02, profile))
            self.assertEqual(r["results"]["settled"]["status"], "rejected", profile)
            self.assertEqual(r["results"]["isolated"]["status"], "rejected", profile)
        b = one_case((0, 1, 0, 0, 6410050, 0.02, "ball"))
        self.assertEqual(b["results"]["settled"]["status"], "no_fix")

    def test_stable_occluder_is_not_a_reliable_center(self):
        from .offset_cargo_scan import sample

        rows = sample((1026, 6511026))["results"]
        self.assertGreater(rows["floor_obstruction"]["error"], 50.0)
        self.assertEqual(rows["floor_obstruction_clear"]["status"], "no_fix")
        for kind in ("empty_basket", "one", "three"):
            self.assertEqual(rows[kind + "_clear"], rows[kind])
            self.assertLess(rows[kind]["error"], 5.0)


if __name__ == "__main__":
    unittest.main()
