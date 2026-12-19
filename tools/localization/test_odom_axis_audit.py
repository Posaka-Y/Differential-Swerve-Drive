import unittest

import numpy as np

from tools.localization.odom_axis_audit import (
    MM_PER_COUNT, Run, bases, distance, fit, increments, score,
)


class AxisAuditTest(unittest.TestCase):
    def test_spin_with_offset(self):
        a = np.pi / 2
        counts = np.array([[0, 0, 0, 0, 0], [1, 1e6, -200*a/MM_PER_COUNT,
                                                -80*a/MM_PER_COUNT, -80*a/MM_PER_COUNT]])
        poses = np.array([[0, 0, 0, 0, 0], [1, 1e6, 0, 0, a]])
        np.testing.assert_allclose(distance(increments(counts, poses, .2)), 0., atol=1e-10)
        counts[1, 3:] += np.array([-100., 100.])/MM_PER_COUNT
        np.testing.assert_allclose(distance(increments(counts, poses, 0)), [100/a, 100/a])

    def test_odd_cancels_and_even_does_not(self):
        model = bases(np.array([0., 0., 1.]), np.array([-10., 10., 1.]), np.ones(3))
        np.testing.assert_allclose(model["gate"], [[0., 20., 0., 0.], [0., 0., 0., 0.]])
        self.assertEqual(model["open"][0, 1], 21.)

    def test_no_target_or_straight_in_fit(self):
        d = np.eye(4).reshape(2, 2, 4)
        runs = [Run(name, np.full((2, 2), v), {"gate": d}, {}, {}, {})
                for name, v in (("c1", 1), ("c2", 3), ("c3", 5), ("s2", 100))]
        rows = score(runs, "gate")
        np.testing.assert_allclose(rows[0][-1], [-6., -6.])
        np.testing.assert_allclose(rows[3][-1], [194., 194.])
        with self.assertRaises(ValueError):
            fit([Run("a1", np.zeros((2, 2)), {"gate": d*0}, {}, {}, {})], "gate")


if __name__ == "__main__":
    unittest.main()
