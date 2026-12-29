import unittest

import numpy as np

from tools.fullrate.steady_ab import plateaus, starts


class SteadyTests(unittest.TestCase):
    def test_plateau_edges_and_freshness(self):
        x = np.zeros((8000, 15), dtype=int)
        x[:, 0] = np.arange(len(x))
        x[:, 1] = x[:, 0] // 5
        x[:, 2] = x[:, 0] % 5
        x[:, 4:7] = 1
        x[600, 5] = 0
        refs = {n: [(0, 0, 0, 30000 if n < 800 else -30000, 0)] for n in range(1600)}
        first, second = sorted(plateaus(x, refs, 0), key=lambda a: a[0, 0])
        self.assertEqual(first[[0, -1], 0].tolist(), [500, 3495])
        self.assertEqual(second[[0, -1], 0].tolist(), [4500, 7495])
        self.assertNotIn(600, first[:, 0])
        self.assertEqual(len(starts(first, 5)), 2996 - 5 - 6)
        refs[300] = [(1, 0, 0, 30000, 0)]
        with self.assertRaises(ValueError):
            list(plateaus(x, refs, 0))

    def test_gap(self):
        x = np.array([[1], [2], [3], [5], [6], [7]])
        self.assertEqual(starts(x, 2).tolist(), [0, 3])
