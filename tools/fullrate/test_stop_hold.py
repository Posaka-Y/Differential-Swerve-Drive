import unittest

import numpy as np

from tools.fullrate.stop_hold import holds, late_runs


class StopHold(unittest.TestCase):
    def test_fresh_and_quiet(self):
        x = np.zeros((2000, 15), dtype=int)
        x[:, 5:7] = 1
        x[100:130, 11] = 80  # initial braking
        x[610, 11] = -256  # one frame
        x[920:923, 11] = 80
        x[921, 5] = 0  # held sample
        x[1200:1210, 12] = 50
        x[1250:1256, 12] = 50  # no new quiet window
        x[1600:1603, 11] = -60
        self.assertEqual(
            [(int(h[0]), len(h)) for h in late_runs(x)], [(1200, 10), (1600, 3)]
        )

    def test_not_initial_hold(self):
        x = np.zeros((3200, 15), dtype=int)
        x[:, 0] = np.arange(len(x))
        x[:, 1] = x[:, 0] // 5
        x[:, 2] = x[:, 0] % 5
        refs = {
            i: [(60000, 0, 0, 1000 if 250 <= i < 300 else 0, 0)] for i in range(640)
        }
        self.assertEqual([(n, int(b[0, 0])) for n, b in holds(x, refs, 0)], [(1, 1500)])
