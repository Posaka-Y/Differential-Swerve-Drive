import unittest

import numpy as np
from scipy.signal import savgol_coeffs

from tools.fullrate.c620_estimator import samples, slope


class EstimatorTest(unittest.TestCase):
    def test_angle_fit(self):
        a = np.random.default_rng(17).normal(size=9)
        for n in range(1, 9):
            expected = a[: n + 1] @ savgol_coeffs(n + 1, 1, deriv=1, use="dot")
            self.assertAlmostEqual(np.diff(a[: n + 1])[::-1] @ slope(n), expected)

    def test_wrap_and_hold(self):
        a = np.zeros((30, 15), dtype=int)
        a[:, 0] = np.arange(30)
        a[:, 5:7] = 1
        a[14, 5] = 0
        for j, step in enumerate((37, -37)):
            a[:, 13 + j] = (8190 + a[:, 0] * step) % 8192
            x, y = samples(a, j)
            self.assertEqual(len(y), [5, 18][j])
            np.testing.assert_allclose(x, step * 60000 / 8192)
        a[15:, 0] += 1
        self.assertEqual(len(samples(a, 1)[1]), 6)
