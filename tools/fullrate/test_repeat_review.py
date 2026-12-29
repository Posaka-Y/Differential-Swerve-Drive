import unittest

import numpy as np

from tools.fullrate.repeat_review import motor_starts


class RepeatReview(unittest.TestCase):
    def test_six_starts(self):
        a = np.zeros((6000, 15), dtype=int)
        a[:, 0] = np.arange(len(a))
        a[:, 1] = a[:, 0] // 5
        a[:, 2] = a[:, 0] % 5
        refs = {}
        diag = []
        for k in range(1200):
            sign = (-1) ** (k // 200)
            cmd = sign * 30000 if 40 <= k % 200 < 140 else 0
            refs[k] = [(0, 0, 0, cmd, 0)]
            if k % 4 == 0:
                diag.append((k * 5, -sign * 200, k >= 200 and k % 200 == 44))
            a[5 * k : 5 * k + 5, 7:9] = [-sign * 100, sign * 100]
        legs = motor_starts(a, refs, 0, diag)
        self.assertEqual([x["release_observed"] for x in legs], [False] + [True] * 5)
        self.assertTrue(
            all(x["pre_i_raw"] == -200 and x["opposed_raw_s"] == 20 for x in legs)
        )
        self.assertEqual([x["round"] for x in legs], [1, 1, 2, 2, 3, 3])
        guarded = motor_starts(a, refs, 0, diag, guard_marker=True)
        self.assertEqual([x["guard_observed"] for x in guarded], [False] + [True] * 5)
        self.assertFalse(any(x["release_observed"] for x in guarded))
        with self.assertRaises(ValueError):
            motor_starts(a[:5000], refs, 0, diag)
        refs[70] = [(0, 0, 0, -30000, 0)]
        with self.assertRaises(ValueError):
            motor_starts(a, refs, 0, diag)
