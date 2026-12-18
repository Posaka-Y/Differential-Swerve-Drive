import math
from types import SimpleNamespace
import unittest

import numpy as np

from .core import Localizer, LossLimits, Match, Odom, Pose, Scan
from .ekf import EkfConfig
from .test_localization import GENERATION, fixture, ray_scan


ZERO = Pose(0., 0., 0.)


def sample(t, x=0., yaw=0.):
    return Odom(t, GENERATION, Pose(x, 0., yaw))


def scan(t):
    return Scan(t, 0., .01, 0., .1, 6., np.ones(30))


def estimator(result, **kwargs):
    loc = Localizer(SimpleNamespace(match=lambda *args: result), ZERO, **kwargs)
    loc.initialize(sample(0.), ZERO)
    return loc


class EkfTest(unittest.TestCase):
    def test_grid_corridor_preserves_tangent(self):
        loc, course = fixture(corridor=True)
        loc.initialize(sample(0.), Pose(.08, -.01, .005))
        self.assertEqual(loc.match_scan(ray_scan(course), 0.).reason, "accepted_partial")
        est = loc.estimate(0.)
        self.assertAlmostEqual(est.map_T_base.x, .08)
        self.assertLess(abs(est.map_T_base.y), .005)
        self.assertAlmostEqual(est.covariance[0, 0], .008**2)
        self.assertLess(est.covariance[1, 1], .005**2)

    def test_oblique_correlated_prior(self):
        cfg = EkfConfig()
        p = cfg.predict(cfg.initial(), ZERO, Pose(1., 0., 0.), 0.)
        m = Match("accepted_partial", 50, .01, correction=Pose(.006, .004, .003),
                  wall_normal_xy=(.6, .8))
        delta, post = cfg.update(p, m)
        tangent = np.array([.8, -.6, 0.])
        self.assertAlmostEqual(tangent @ delta, 0.)
        self.assertAlmostEqual(tangent @ post @ tangent, tangent @ p @ tangent)
        self.assertGreater(np.linalg.eigvalsh(post).min(), 0.)

    def test_partial_travel_degrades_then_latches_and_resets(self):
        limits = LossLimits(degraded_sigma_m=.0081, lost_sigma_m=.0082)
        loc = estimator(Match("accepted_partial", 50, .01, correction=ZERO,
                              wall_normal_xy=(0., 1.)), limits=limits)
        states = []
        for i in range(1, 11):
            t = i/100
            loc.add_odom(sample(t, i*.1))
            loc.match_scan(scan(t), t)
            states.append(loc.estimate(t).status)
        self.assertIn("partially_localized", states)
        self.assertIn("degraded", states)
        self.assertEqual(states[-1], "lost")
        self.assertLess(loc.distance, limits.degraded_m)
        loc.initialize(sample(t), ZERO)
        self.assertEqual(loc.estimate(t).status, "odom_only")

    def test_turn_noise_wrap_and_yaw_limits(self):
        cfg = EkfConfig()
        p = cfg.predict(cfg.initial(), Pose(0., 0., math.pi-.1), Pose(0., 0., .1-math.pi), 0.)
        self.assertAlmostEqual(p[2, 2]-cfg.initial()[2, 2], .2*cfg.yaw_var_per_rad)
        loc = estimator(None, ekf=EkfConfig(yaw_var_per_rad=.001))
        loc.add_odom(sample(.01, yaw=.1))
        self.assertEqual(loc.estimate(.01).status, "degraded")
        loc.add_odom(sample(.02, yaw=.35))
        self.assertEqual(loc.estimate(.02).status, "lost")

    def test_delayed_interpolated_updates_equal_in_order(self):
        m = Match("accepted", 60, .01, correction=Pose(.002, -.001, .001))
        direct, delayed = estimator(m), estimator(m)
        delayed.add_odom(sample(.04, .12, .08))
        for t in (.01, .02):
            direct.add_odom(sample(t, 3*t, 2*t))
            self.assertEqual(direct.match_scan(scan(t), t).reason, "accepted")
            self.assertEqual(delayed.match_scan(scan(t), .04).reason, "accepted")
        direct.add_odom(sample(.04, .12, .08))
        a, b = direct.estimate(.04), delayed.estimate(.04)
        np.testing.assert_allclose(list(vars(a.map_T_base).values()), list(vars(b.map_T_base).values()))
        np.testing.assert_allclose(a.covariance, b.covariance)

    def test_turn_drift_and_correlated_returns(self):
        cfg = EkfConfig()
        prior = cfg.predict(cfg.initial(), ZERO, Pose(0., 0., 1.), 0.)
        m = Match("accepted", 300, .016, correction=Pose(0., 0., math.radians(1.)))
        _, _, r, _ = cfg.observation(prior, m)
        self.assertGreater(r[0, 0], .004**2)
        self.assertIsNotNone(cfg.update(prior, m))

    def test_rms_count_and_noise_floor(self):
        cfg = EkfConfig()
        def variance(count, rms):
            m = Match("accepted", count, rms, correction=ZERO)
            return cfg.update(cfg.initial(), m)[1][0, 0]
        self.assertLess(variance(100, .04), variance(25, .04))
        self.assertLess(variance(25, .02), variance(25, .04))
        self.assertEqual(variance(25, .001), variance(100, 0.))
        self.assertGreater(variance(100, 0.), 0.)

    def test_outliers_count_as_contradictions(self):
        m = Match("accepted", 50, .01, correction=Pose(.08, 0., 0.))
        loc = estimator(m)
        for i in range(1, 9):
            t = i/100
            loc.add_odom(sample(t))
            rejected = loc.match_scan(scan(t), t)
            self.assertEqual(rejected.reason, "innovation_outlier")
            self.assertIsNone(rejected.correction)
            self.assertEqual(loc.estimate(t).map_T_base, ZERO)
        self.assertEqual(loc.estimate(t).status, "lost")
        legacy = estimator(m, filter="fixed_gain")
        legacy.match_scan(scan(0.), 0.)
        self.assertAlmostEqual(legacy.estimate(0.).map_T_base.x, .04)
