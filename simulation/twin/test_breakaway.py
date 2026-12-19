import unittest

import numpy as np

from simulation.twin.breakaway import NM, estimate, harmonic, parameters, sync


class BreakawayTest(unittest.TestCase):
    def test_fit(self):
        u = np.random.default_rng(2).normal(size=905) * 500
        y = np.zeros_like(u)
        for i in range(4, len(u)):
            y[i] = y[i - 1] + (1 - np.exp(-0.2)) * (0.8 * u[i - 4] - y[i - 1])
        y[63:78] = np.nan
        u[310] = np.nan
        model, err, direct, _ = estimate(u, y)
        np.testing.assert_allclose(model, [4, 5, 0.8], atol=0.001)
        self.assertLess(err, direct / 100)
        self.assertGreater(estimate(u, y, (14, 5, 0.8))[1], 10)

    def test_sync(self):
        blocks = [{"first_ms": i * 5, "first_applied16": i} for i in range(3)]
        self.assertEqual(sync(blocks, {0: 100, 1: 105, 2: 109}), (100, 1))
        a = np.linspace(0, 10, 200)
        self.assertAlmostEqual(harmonic(np.cos(a + 0.5), a), 1)

    def test_joint_units(self):
        self.assertAlmostEqual(NM * 16384, 2 * 20 * 0.3 * 0.8 * 11 / 32)
        entries = parameters([(0, 5, 1)] * 6)["parameters"]
        self.assertAlmostEqual(1 / (1 + entries["lag_ms"]["value"]), 1 - np.exp(-0.2))
        self.assertIsNone(entries["drive_static_nm1"]["value"])
