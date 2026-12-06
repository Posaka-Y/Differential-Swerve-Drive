import unittest

import numpy as np

from compare_drive_feedback import lateral_correction


class LateralCorrectionTest(unittest.TestCase):
    def test_diagonal_scale_and_missing_drive(self):
        times = np.arange(0, 501, 10)
        velocity = np.tile([2.5, -2.5], (len(times), 1))
        # Contact scales both drive components by 0.8. J4 additionally undercounts by 2%.
        pose = np.column_stack((.002 * times, -.00196 * times, times * 0))
        valid = (times < 160) | (times >= 250)
        velocity[~valid] = np.nan
        rates, offsets = lateral_correction(times, pose, velocity, "direction", valid)
        expected = np.where(((times >= 100) & (times < 160)) | (times >= 350), -.04, 0.)
        np.testing.assert_allclose(rates[:, 1], expected)
        np.testing.assert_allclose(offsets[:, 1], np.cumsum(expected) * .01)
        for i in range(1, len(times) + 1):
            _, prefix = lateral_correction(times[:i], pose[:i], velocity[:i], "direction", valid[:i])
            np.testing.assert_allclose(prefix[-1], offsets[i - 1])

    def test_guarded_gap_expiry_and_direction_change(self):
        times = np.arange(0, 1401, 10)
        velocity = np.tile([2., -2.], (len(times), 1))
        valid = times < 800
        velocity[~valid] = np.nan
        body = np.tile([2., -1.96], (len(times), 1))
        def replay(body):
            pose = np.column_stack((np.cumsum(body*.01, axis=0), np.zeros(len(body))))
            return lateral_correction(times[:len(body)], pose, velocity[:len(body)], "guarded", valid[:len(body)])
        rates, offsets = replay(body)
        np.testing.assert_allclose(rates[(times >= 800) & (times <= 1030), 1], -.04)
        np.testing.assert_array_equal(rates[times > 1030], 0.)
        for end in (80, 85, 103, 117):
            _, partial = replay(body[:end])
            np.testing.assert_allclose(partial[-1], offsets[end - 1])
        body[times >= 850, 1] = -1.7
        body[times >= 880, 1] = -1.96
        changed, _ = replay(body)
        np.testing.assert_array_equal(changed[times >= 850], 0.)

    def test_no_forward_reference(self):
        times = np.arange(0, 501, 10)
        velocity = np.tile([0., 2.], (len(times), 1))
        pose = np.column_stack((times * 0, .0018 * times, times * 0))
        correction, _ = lateral_correction(times, pose, velocity, "direction")
        np.testing.assert_array_equal(correction, 0.)
