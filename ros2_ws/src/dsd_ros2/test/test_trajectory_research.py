"""Offline trajectory regression tests. No ROS context or SIL process required."""

import math
import unittest

from dsd_ros2 import planner_node as pl
from trajectory_bench import TURN, packets, wire


class GeometryTests(unittest.TestCase):
    def test_all_joins(self):
        eps = 1e-6
        for center in (pl.ARC, pl.HALF - pl.ARC, pl.HALF + pl.ARC, 2 * pl.HALF - pl.ARC):
            for u in (-0.2, -0.1, 0.0, 0.1, 0.2):
                s = center + u
                p, v = pl.eight(s, hermite=True)
                left, a = pl.eight(s - eps, hermite=True)
                right, b = pl.eight(s + eps, hermite=True)
                self.assertLess(abs((right - left) / (2 * eps) - v), 1e-8)
                self.assertLess(abs((b - v) / eps - (v - a) / eps), 3e-5)
                if abs(u) == 0.2:
                    self.assertLess(abs(p - pl.eight(s)[0]), 1e-12)
                    self.assertLess(abs(v - pl.eight(s)[1]), 1e-12)

    def test_equal_time_and_phase(self):
        for t in range(6915):
            a = pl.sample("figure8", t / 1000)
            b = pl.sample("figure8", t / 1000, hermite=True)
            self.assertLess(abs(a[0] - b[0]), 0.005)
        for phase in range(0, 20000, 1000):
            before = wire(packets("figure8", phase))
            after = wire(packets("hermite", phase))
            self.assertGreater(before[2], 3600)
            self.assertLess(after[0], 1.0)
            self.assertLess(after[1], before[1] * 0.95)
            self.assertLess(after[2], min(3600, before[2] * 0.65))

    def test_unrelated_routes(self):
        for route in ("axis_cycle", "straight", pl.WaypointTrajectory(TURN)):
            args = route, 1, 1, 1010000, 0
            self.assertEqual(pl.chunk(*args), pl.chunk(*args, hermite=True))


class OfflineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import trajectory_candidates as tc
        except ModuleNotFoundError as exc:
            if exc.name not in ("scipy", "numpy"):
                raise
            raise unittest.SkipTest("offline solver requires SciPy") from exc
        cls.tc = tc

    def test_straight(self):
        # Inscribed polygon with a face normal aligned with +x.
        path = self.tc.through([(0, 0, 0), (4, 0, 0)])
        route = self.tc.Timed(path, n=1000)
        expected = 2 + 2 / (6 * math.cos(math.pi / 16))
        self.assertAlmostEqual(route.duration, expected, places=4)
        self.assertAlmostEqual(route.sample(route.duration / 2).position.real, 2.0)
        with self.assertRaises(ValueError):
            self.tc.Timed(path, duration=1.0)

    def test_constraints_at_both_ends(self):
        path = self.tc.through(TURN)
        route = self.tc.Timed(path)
        caps, rows = self.tc.coefficients(path, route.s)
        x = route.v**2
        self.assertTrue((x <= caps + 1e-8).all())
        for idx in (slice(1, None), slice(None, -1)):
            demand = rows[idx, 0] * route.u[:, None] + rows[idx, 1] * x[idx, None]
            self.assertLessEqual(abs(demand).max(), 1 + 1e-8)
        self.assertGreater(route.v[1:-1].min(), 0.0)

    def test_smoothing_endpoint(self):
        path = self.tc.figure_path(lambda s: pl.eight(s, hermite=True))
        T = pl.DURATION["figure8"]
        raw = self.tc.Timed(path, duration=T)
        smooth = self.tc.Timed(path, duration=T, window=0.1)
        self.assertGreater(wire(packets(raw))[2], 3600)
        self.assertLess(wire(packets(smooth))[2], 3600)
        for t in (0, T):
            r = smooth.sample(t)
            self.assertLess(abs(r.position) + abs(r.velocity) + abs(r.acceleration), 1e-9)

    def test_redirect_requires_validation(self):
        old = pl.WaypointTrajectory([(0, 0, 0), (0, 2, 0)])
        for goal, feasible in ((0.5 + 3j, True), (0.1 + 0.8j, False)):
            route = self.tc.Redirect(old, 1.1, goal, 2.0)
            for a, b in zip(old.sample(1.1)[:3], route.sample(1.1)[:3]):
                self.assertLess(abs(a - b), 1e-10)
            self.assertEqual(route.sample(3.1).position, goal)
            peaks = list(
                map(max, zip(*(wire(packets(route, phase)) for phase in range(0, 20000, 1000))))
            )
            self.assertEqual(peaks[0] < 1 and peaks[1] < 540 and peaks[2] < 3600, feasible)

    def test_singularity_and_wire_counterexample(self):
        # Module 2 lies at -0.25i. At s=.5 its body velocity coefficient
        # is exactly epsilon. Nearby paths pass knot checks but fail on wire.
        import numpy as np
        from scipy.interpolate import make_interp_spline

        s = np.linspace(0, 1, 10)
        for eps in (0.0, 0.001, 0.01):
            path = make_interp_spline(
                s, np.column_stack(((-0.25 + eps) * s, np.zeros_like(s), s - 0.5)), k=5
            )
            if eps == 0:
                with self.assertRaisesRegex(ValueError, "singular module"):
                    self.tc.Timed(path)
            else:
                route = self.tc.Timed(path)
                # Equal x/y and yaw order removes the former wire-only overspeed.
                self.assertLess(wire(packets(route))[0], 1.05)
