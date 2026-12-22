import unittest

import numpy as np

from tools.fullrate.step3_control import references
from tools.fullrate.trench_braking import (
    TICK,
    TrenchFourSmooth,
    candidate,
    residual,
    transfer,
)


class BrakingTest(unittest.TestCase):
    def test_profiles_do_not_mutate_field_defaults(self):
        alternative = candidate("blue", 2.0, 0.65, 1.05)
        plan = TrenchFourSmooth(2.0, "blue", field_margin=True)
        self.assertGreater(alternative.duration, plan.duration)
        self.assertEqual(plan.duration, candidate("blue", 2.0, 0.95).duration)
        self.assertEqual(plan.leg_type.high_speed_brake_max, 0.95)
        self.assertEqual(alternative.sample(alternative.duration).position, 0j)
        self.assertEqual(alternative.home, plan.home)
        with self.assertRaises(ValueError):
            candidate("blue", 2.0, 0.0)

    def test_identity_residual_preserves_time_and_sign(self):
        plan = candidate("blue", 1.5, 0.78)
        _, ref = references(plan, "blue")
        ref = ref[:-9]
        t = np.arange(len(ref)) * TICK
        log = np.column_stack((t, 0.01 * np.sin(t), -0.02 * np.cos(t), 0.003 * t))
        path = ref.copy()
        path[:, 0] += 0.005
        bias = residual(log, plan, ref, path)
        np.testing.assert_allclose(
            transfer(bias, plan, ref, path), log[:, 1:], atol=1e-9
        )
