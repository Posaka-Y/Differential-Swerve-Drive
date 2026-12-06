import unittest

import numpy as np
from scipy.spatial.transform import Rotation

from inertial_slip import combine_drive, gravity_and_bias, lateral_correction, level_interval_acceleration


class InertialSlipTest(unittest.TestCase):
    def test_stationary_tilt_and_gyro_bias(self):
        attitude = Rotation.from_euler("ZYX", [42, -8, 5], degrees=True)
        force = np.tile(attitude.inv().apply([0., 0., 9.81]), (50, 1))
        gyro = np.tile([.013, -.021, .01], (50, 1))
        initial, bias = gravity_and_bias(force, gyro)
        result = level_interval_acceleration(np.arange(50)*20., force, gyro, initial, bias)
        np.testing.assert_allclose(result, 0., atol=1e-12)

    def test_low_rate_and_stale_drive(self):
        times = np.arange(0., 2001., 10.)
        pose = np.column_stack((.002*times, .00196*times, times*0))
        low = times[::10]
        rates, offset = lateral_correction(times, pose, low, low, np.zeros((len(low), 2)))
        np.testing.assert_array_equal(offset, 0.)
        valid = times <= 1000
        drive = np.tile([2., 2.], (len(times), 1))
        drive[~valid] = np.nan
        combined, _ = combine_drive(times, pose, rates, drive, valid)
        self.assertGreater(combined[100, 1], .02)
        np.testing.assert_array_equal(combined[times > 1240], 0.)

    def test_causal_slip_and_missing_imu(self):
        t = np.arange(0., 2400., 10.)
        stamps = np.arange(0., 2400., 20.)
        stamps = stamps[(stamps <= 1450) | (stamps >= 1800)]
        ready = stamps+30
        accel = np.zeros((len(stamps), 2))
        lateral = np.where((t >= 1050) & (t < 1550), 1.96, 2.)
        pose = np.column_stack((.002*t, .01*np.cumsum(lateral), t*0))
        rates, offset = lateral_correction(t, pose, stamps, ready, accel)
        self.assertAlmostEqual(rates[125, 1], .04)
        np.testing.assert_array_equal(rates[(t >= 1700) & (t < 1840)], 0.)
        for end in (74, 120, 145, 161, 181, 210):
            valid = ready <= t[end]
            r, delta = lateral_correction(t[:end+1], pose[:end+1], stamps[valid], ready[valid], accel[valid])
            np.testing.assert_allclose(r, rates[:end+1])
            np.testing.assert_allclose(delta, offset[:end+1])
        with self.assertRaises(ValueError):
            lateral_correction(t, pose, stamps, stamps-1, accel)
