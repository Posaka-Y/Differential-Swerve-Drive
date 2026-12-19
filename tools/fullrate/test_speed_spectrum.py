import unittest

import numpy as np

from tools.fullrate.speed_spectrum import SPEEDS, peaks
from tools.fullrate.steady_ab import plateaus


class SpeedSpectrumTests(unittest.TestCase):
    def test_speed_specific_peaks(self):
        t = np.arange(2050) / 1000
        for rpm in SPEEDS:
            for order in (14, 28):
                frequency = rpm * 19 / (32 / 11) / 60 * order
                data = np.tile(np.sin(2 * np.pi * frequency * t), (9, 1))
                result = peaks(data)
                self.assertEqual(result["peaks_hz_above_5"]["wheel"], round(frequency))

    def test_speed_specific_segments(self):
        a = np.zeros((6200, 15), dtype=int)
        a[:, 0] = np.arange(len(a))
        a[:, 1] = a[:, 0] // 5
        a[:, 2] = a[:, 0] % 5
        a[:, 4:7] = 1
        for rpm in SPEEDS:
            refs = {
                n: [(0, 0, 0, rpm * (1000 if n < 620 else -1000), 0)]
                for n in range(1240)
            }
            pair = list(plateaus(a, refs, 0, rpm))
            self.assertEqual([len(x) for x in pair], [2096, 2096])
            with self.assertRaises(ValueError):
                list(plateaus(a, refs, 0, rpm + 1))

        for accel in (-1, 1, -2, 2):
            refs = {
                n: [(0, 0, 0, 45000 if n < 620 else -45000, accel)] for n in range(1240)
            }
            if abs(accel) == 1:
                self.assertEqual(len(list(plateaus(a, refs, 0, 45))), 2)
                refs[275] = [(0, 0, 0, 45000, 0)]
            with self.assertRaises(ValueError):
                list(plateaus(a, refs, 0, 45))
