"""Offline checks for offsets, turn clearance, measurement loss and field invariants."""

import math
import unittest

from .displaced import (
    PAD,
    head_gap,
    home,
    interval_extrema,
    measured_route,
    plus,
    route,
    turn,
)
from .geometry import LANES, rotate
from .offset_study import classify, sample


class Displaced(unittest.TestCase):
    def test_fixed_cannot_pick_a_far_lip(self):
        for i, g in enumerate(LANES):
            zero = home(g)
            for delta in ((0.045, 0.0), (0.0, 0.30), (0.0, -0.30)):
                p = plus(zero, delta)
                fixed = route(i, p, "fixed")
                self.assertEqual(classify(fixed, p), "grip")
                self.assertEqual(classify(route(i, p), p), "pass")

    def test_world_mirror_preserves_front_numbers_and_roll_direction(self):
        for side in (0, 1):
            for i, g in enumerate(LANES):
                pose = plus(home(g), (0.035, -0.32))
                p = measured_route(side, 3 - i if side else i, rotate(side, pose))
                self.assertEqual(p.index, i)
                self.assertAlmostEqual(p.pickup[1], g["retake_grasp"][1], places=6)
                self.assertLess(p.angle, 0.0)
                self.assertAlmostEqual(p.basket_at(p.aligned)[1], g["y"], places=6)
                self.assertLess(math.dist(p.basket_at(g["place"]), g["target"]), 1e-7)
                self.assertAlmostEqual(head_gap(g, p.basket_at(g["place"])), 0.0525, places=6)

    def test_arc_bounds_include_inner_extrema(self):
        center = (1.27, 2.481)
        r = (0.63, 0.17)
        for lo, hi in ((-0.5, 0.6), (0.6, -0.5), (-2.0, 1.5)):
            extrema = interval_extrema(center, r, lo, hi)
            for n in range(1001):
                a = lo + n / 1000 * (hi - lo)
                xy = plus(center, turn(r, a))
                for k in range(2):
                    self.assertLessEqual(xy[k], max(v[k] for v in extrema) + 1e-9)
                    self.assertGreaterEqual(xy[k], min(v[k] for v in extrema) - 1e-9)

    def test_outer_wall_distinguishes_slide_from_pivot(self):
        for s in (0, 1):
            for lane_no, dy in ((1, 300), (4, -300)):
                obs = sample(s, lane_no - 1, 0, dy)
                self.assertEqual(obs["slide"], "wood")
                self.assertEqual(obs["pivot"], "pass")
            self.assertEqual(sample(s, 1, 0, 300)["slide"], "pass")

    def test_figure_uses_the_selected_method(self):
        result = sample(0, 0, -45, 325)
        self.assertEqual(result["fixed_detail"]["status"], ["grip"] * 3)
        self.assertEqual(result["slide_detail"]["status"], ["wood"] * 3)
        pivot = result["pivot_detail"]
        self.assertEqual(pivot["status"], ["pass", "margin", "margin"])
        self.assertEqual(pivot["gap_mm"], 7.5)
        self.assertGreater(pivot["drive_s"], result["fixed_detail"]["drive_s"])

    def test_margin_bound_and_uncertainty(self):
        for i, g in enumerate(LANES):
            p = route(i, plus(home(g), (-0.045, 0.325)))
            self.assertTrue(p.allowed())
            self.assertFalse(p.allowed(0.005))
            for shift in ((-0.0525, 0.0), (0.0, 0.3335), (0.0, -0.3335)):
                self.assertFalse(route(i, plus(home(g), shift)).allowed())
            with self.assertRaises(ValueError):
                route(i, plus(home(g), (0.0, 0.334)))
            with self.assertRaises(ValueError):
                p.allowed(-0.001)
        for invalid in ((math.inf, 0), (0.2, math.nan), (4.85, 2.481)):
            with self.assertRaises(ValueError):
                route(2, invalid)

    def test_no_snap_to_estimate_or_target(self):
        g = LANES[2]
        truth = plus(home(g), (0.020, 0.3))
        for error in [(0.02, 0.0), (-0.01, 0.015), (0.002, -0.003)]:
            p = route(2, plus(truth, error))
            self.assertAlmostEqual(
                math.dist(p.basket_at(g["place"], truth), g["target"]), math.hypot(*error), places=8
            )
            self.assertAlmostEqual(p.errors(truth)["xy_mm"], 1000 * math.hypot(*error))
        self.assertEqual(classify(route(2, plus(truth, (0.02, 0))), truth), "grip")
        self.assertEqual(classify(route(2, plus(truth, (0.002, -0.003))), truth), "pass")

    def test_sweep_covers_declared_radius(self):
        for i, g in enumerate(LANES):
            for dx in (-0.035, 0.0, 0.045, 0.25, 1.338, 2.0, 2.6):
                for y in (-0.3, 0.0, 0.3):
                    p = route(i, plus(home(g), (dx, y)))
                    self.assertTrue(p.allowed(0.01))
                    for k in range(32):
                        err = turn((0.01, 0.0), k * math.pi / 16)
                        self.assertGreaterEqual(p.swept_front_gap(plus(p.source, err)), PAD - 1e-7)


if __name__ == "__main__":
    unittest.main()
