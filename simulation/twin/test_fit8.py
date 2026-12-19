import unittest

import numpy as np

from simulation.isaac_sim.adhesion import update

from . import fit8, lab


class AdhesionTests(unittest.TestCase):
    def test_recovery_rolling_and_scrub(self):
        rpm = np.array([[0, 0], [1, 0], [0, 1], [-1, 0], [0, -1]])
        q = np.zeros(5)
        for _ in range(1000):
            q = update(q, rpm, 0.001)
        self.assertAlmostEqual(q[0], 1 - np.exp(-1))
        np.testing.assert_allclose(q[1:3], q[3:])
        self.assertLess(q[1:3].max(), 0.15)

    def test_dissipation(self):
        rng = np.random.default_rng(8)
        q = np.ones(100)
        for _ in range(500):
            rpm = rng.normal(0, 50, (100, 2))
            q = update(q, rpm, 0.001)
            self.assertTrue(((q >= 0) & (q <= 1)).all())
            omega = rpm[:, 1] * np.pi / 30
            resistance = -q * 1200 / 3 * 0.0002014 * np.sign(omega)
            self.assertTrue((resistance * omega <= 0).all())
        for x in (-1, 1201):
            with self.assertRaises(ValueError):
                lab.lane(fit8.candidate(x), 0)

    def test_loss(self):
        a = dict.fromkeys(fit8.fit6.KEYS, 0.0)
        self.assertEqual(fit8.loss(a, a), 0)
        self.assertEqual(fit8.loss(a, dict(a, start5_ms=np.nan)), np.inf)
        self.assertEqual(fit8.loss(dict(a, start5_ms=np.nan), a), 0)
