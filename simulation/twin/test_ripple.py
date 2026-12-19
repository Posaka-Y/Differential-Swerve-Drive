import unittest

import numpy as np

from .ripple import difference, harmonic, ripple, spectrum


class TestRipple(unittest.TestCase):
    def test_orders(self):
        b = np.arange(8192) * 2 * np.pi / 8192
        v = 5 + np.sin(14 * b) + 2 * np.cos(28 * b)
        self.assertAlmostEqual(harmonic(v, b, 14), 0.2)
        self.assertAlmostEqual(harmonic(v, b, [14, 28]), 1)

    def test_wrap(self):
        raw = np.array([[8180, 2], [4, 8178]], dtype=np.uint16)
        np.testing.assert_allclose(
            difference(raw, np.array([0, 20])), [[5.859375, -5.859375]]
        )

    def test_alias(self):
        t = np.arange(1200) / 200
        x = np.sin(2 * np.pi * 93 * t)
        for stride, expected in [(1, 93), (4, 7)]:
            f, p, _ = spectrum(t[::stride], x[::stride])
            self.assertAlmostEqual(f[p.argmax()], expected)
        a = np.ones((3, 3))
        np.testing.assert_allclose(ripple(t, a)[::4], ripple(t[::4], a))

    def test_two_rotors(self):
        a = np.arange(1000) * 0.011
        b = np.column_stack((a, -1.04 * a))
        x = 5 + np.sin(14 * b[:, 0]) + 2 * np.cos(28 * b[:, 1])
        self.assertAlmostEqual(harmonic(x, b, [14, 28]), 1)

    def test_fit(self):
        from .ripple import fit

        t = np.arange(1200) / 200
        x = np.cos(2 * np.pi * t[:, None] * [3, 46, 92]) * [1, 2, 3]
        np.testing.assert_allclose(
            fit(t, x), np.diag([1, 2, 3]) / np.sqrt(2), atol=1e-12
        )
