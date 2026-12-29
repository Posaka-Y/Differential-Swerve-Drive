import unittest

import numpy as np

from tools.drive_mode_identification import fit, predict, windows


class TestDriveModes(unittest.TestCase):
    def test_gaps(self):
        rows = np.zeros((6, 7))
        rows[:, 0] = [0, 20, 40, 80, 100, 120]
        self.assertEqual(len(windows(rows, 2)), 2)
        self.assertEqual(len(windows(rows, 3)), 0)

    def test_known_system(self):
        for coupled in (False, True):
            c = 0.2 if coupled else 0
            weights = np.array([[0.7, c], [-c, 0.6], [0.3, c], [c, 0.4], [0.2, -0.1]])
            x = np.random.default_rng(15).normal(size=(500, 7))
            x[:, 0] = np.arange(len(x)) * 20
            for i in range(len(x) - 1):
                x[i + 1, 1:3] = np.r_[x[i, 1:5], 1] @ weights
            train = windows(x[:300], 1)
            test = windows(x[300:], 5)
            a, b = [fit(train, 3, k) for k in (False, True)]
            np.testing.assert_allclose(b, weights, atol=1e-10)
            np.testing.assert_allclose(predict(test, 3, b), 0, atol=1e-10)
            if coupled:
                self.assertGreater(np.std(predict(test, 3, a)), 0.1)
            else:
                np.testing.assert_allclose(a, b, atol=1e-10)
