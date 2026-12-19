import unittest

import numpy as np

from tools.localization.core import Localizer, Odom, Pose, Scan
from tools.localization.perimeter import CappedHalf, PerimeterMatcher, ProjectedFusion


class TestPerimeter(unittest.TestCase):
    def setUp(self):
        self.matcher = PerimeterMatcher([6., 4.])
        self.mount = Pose(.275, 0., 0.)
        self.wall = np.column_stack((np.ones(100), np.linspace(-1., 1., 100)))

    def test_partial_discards_tangent_even_with_correlated_prior(self):
        start = Pose(2.02, .2, .01)
        match = self.matcher.match(self.wall, start, self.mount)
        self.assertEqual(match.reason, "accepted_partial")
        self.assertEqual(match.wall_normal_xy, (1., 0.))
        self.assertAlmostEqual(match.correction.x, -.02)
        self.assertAlmostEqual(match.correction.yaw, -.01)
        fusion = ProjectedFusion()
        fusion.reset()
        fusion.P[0, 1] = fusion.P[1, 0] = .00002
        out = fusion.update(match, start, Pose(2.02, 1.2, 0.))
        self.assertEqual(out.y, start.y)
        self.assertLessEqual(abs(out.x - start.x) + abs(out.yaw - start.yaw), .008001)
        self.assertGreater(np.linalg.eigvalsh(fusion.P).min(), 0.)
        self.assertGreaterEqual(match.measurement_covariance[0, 0], .005**2)

    def test_two_faces_clutter_short_wall_and_outside(self):
        side = np.column_stack((np.linspace(-1., .8, 100), np.full(100, 2.)))
        clutter = np.full((30, 2), .4)
        full = self.matcher.match(np.vstack((self.wall, side, clutter)),
                                  Pose(1.98, .01, .02), self.mount)
        self.assertEqual(full.reason, "accepted")
        np.testing.assert_allclose(list(vars(full.correction).values()), [.02, -.01, -.02], atol=1e-6)
        for points in [self.wall[:23], self.wall * [1, .01], clutter, self.wall + [1., 0.]]:
            self.assertIsNone(self.matcher.match(points, Pose(2., 0., 0.), self.mount).correction)

    def test_dropout_generation_change_and_reset(self):
        fusion = ProjectedFusion()
        loc = Localizer(self.matcher, self.mount, fusion=fusion)
        def sample(i, boot=1):
            return Odom(i * .01, (boot, 1, 1), Pose(0., 0., 0.))
        loc.initialize(sample(0), Pose(2.01, .2, 0.))
        a = np.linspace(-.7, .7, 101)
        scan = Scan(0., a[0], a[1] - a[0], 0., .3, 7., .725 / np.cos(a))
        self.assertEqual(loc.match_scan(scan, 0.).reason, "accepted_partial")
        self.assertEqual(loc.match_scan(scan, 0.).reason, "old_scan")
        for i in range(1, 41):
            loc.add_odom(sample(i))
        self.assertEqual(loc.estimate(.4).status, "odom_only")
        self.assertEqual(loc.match_scan(scan, .4).reason, "stale_scan")
        loc.add_odom(sample(51))
        self.assertIsNone(fusion.previous)
        loc.add_odom(sample(52, 2))
        self.assertEqual(loc.estimate(.52).status, "needs_initialization")

    def test_half_turn_has_the_same_residual(self):
        # Even perfect returns cannot select between the two seeds.
        side = np.column_stack((np.linspace(-1., .8, 100), np.full(100, 1.8)))
        walls = np.vstack((self.wall, side))
        for seed in (Pose(2., .2, 0.), Pose(-2., -.2, np.pi)):
            result = self.matcher.match(walls, seed, self.mount)
            self.assertEqual(result.reason, "accepted")
            self.assertLess(result.rms_m, 1e-12)

    def test_stationary_parallel_panel_counterexample(self):
        # A sustained, coherent foreground can pass the geometric tests.
        # Record the limitation: a per-step bound cannot bound cumulative drift.
        for fusion in (ProjectedFusion(), CappedHalf()):
            initial = Pose(2., 0., 0.)
            loc = Localizer(self.matcher, self.mount, fusion=fusion)
            loc.initialize(Odom(0., (1, 1, 1), initial), initial)
            a = np.linspace(-.7, .7, 101)
            last = initial.x
            for i in range(61):
                t = i * .05
                if i:
                    loc.add_odom(Odom(t, (1, 1, 1), initial))
                distance = .725 if i == 0 else .685
                scan = Scan(t, a[0], a[1] - a[0], 0., .30, 7., distance / np.cos(a))
                match = loc.match_scan(scan, t)
                self.assertEqual(match.reason, "accepted_partial")
                x = loc.estimate(t).map_T_base.x
                self.assertLessEqual(abs(x - last), .008001)
                last = x
            self.assertGreater(x - initial.x, .039)
