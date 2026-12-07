import unittest

import numpy as np

from analyze_wall_timing import fit_shift


class WallTimingTest(unittest.TestCase):
    def test_recovers_shift_separately_from_range_scale_and_origin(self):
        odom_time = np.arange(0, 6, .005)
        scan_time = np.arange(.3, 5.7, .025)

        def path(t):
            return 100 * np.sin(2 * t) + 40 * np.cos(4.7 * t)

        result = fit_shift(odom_time, path(odom_time), scan_time,
                           1.015 * path(scan_time + .065) + 2000)
        self.assertEqual(result['shift_ms'], 65)
        self.assertLess(result['rmse_mm'], .01)
        self.assertFalse(result['search_limit_hit'])

    def test_constant_speed_exposes_missing_timing_information(self):
        odom_time = np.arange(0, 6, .005)
        scan_time = np.arange(.3, 5.7, .025)
        result = fit_shift(odom_time, 30 * odom_time, scan_time, 30 * scan_time + 2000)
        self.assertEqual(result['near_min_ms'], [-200, 200])


if __name__ == '__main__':
    unittest.main()
