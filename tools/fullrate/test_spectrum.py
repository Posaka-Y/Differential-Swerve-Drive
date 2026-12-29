import unittest

import numpy as np
from scipy import signal

from tools.fullrate.spectrum import cross, order_amplitudes, spectra


class SpectrumTests(unittest.TestCase):
    def test_welch(self):
        x = np.random.default_rng(4).normal(size=(2, 6900))
        f, z = spectra(x)
        freq, power = signal.welch(
            x, fs=1000, nperseg=1000, window="hann", noverlap=500
        )
        np.testing.assert_allclose(f, freq)
        np.testing.assert_allclose((abs(z) ** 2).mean(1), power)

    def test_phase(self):
        t = np.arange(4000) / 1000
        _, z = spectra(np.cos(2 * np.pi * 92 * t + np.array([[0], [np.pi / 3]])))
        np.testing.assert_allclose(cross(z[0, :, 92], z[1, :, 92]), [1, 60])

    def test_order(self):
        a = np.arange(8192)
        amplitudes = order_amplitudes(a, 194 + 15 * np.sin(2 * np.pi * 28 * a / 8192))
        self.assertEqual(amplitudes.argmax() + 1, 28)
        self.assertAlmostEqual(amplitudes.max(), 15)
