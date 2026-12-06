import unittest

import numpy as np

from calibrate_distance import surveyed_wall_gain
from calibrate_lidar import rotation


class SurveyedWallTest(unittest.TestCase):
    def test_oblique_reverse_motion_and_precalibrated_input(self):
        seed = np.array([1.5, 2., .3])
        mount = np.array([.25, -.04, .2])
        end_yaw = .15
        normal_deg = 35.
        normal = rotation(np.deg2rad(normal_deg))[:, 0]
        previous_gain, actual_gain = 1.012, 1.005
        raw_xy = np.array([-2., -.3])
        true_xy = seed[:2] + rotation(seed[2]) @ (raw_xy * actual_gain)
        heading = seed[2] + end_yaw
        origin = true_xy + rotation(heading) @ mount[:2]
        offset = origin @ normal + 1.4
        angles = np.linspace(.3, -.3, 51)
        ranges = (offset-origin @ normal) / np.cos(heading+mount[2]+angles-np.deg2rad(normal_deg))
        data = dict(seed=seed, laser=mount, angles=angles, f405_distance_gain=previous_gain,
                    ranges=np.array([ranges, ranges*.5]), enabled=[True, False],
                    odom=np.tile(np.r_[raw_xy * previous_gain, end_yaw], (2, 1)))
        result = surveyed_wall_gain(data, (normal_deg, offset), (-20., 20.))
        self.assertAlmostEqual(result['distance_gain'], actual_gain)
        self.assertEqual(result['scan_index'], 0)
        self.assertEqual(result['beams'], 51)
        with self.assertRaisesRegex(ValueError, 'endpoint returns'):
            surveyed_wall_gain(data, (normal_deg, offset), (60., 70.))
        data['odom'] *= .01
        with self.assertRaisesRegex(ValueError, 'displacement'):
            surveyed_wall_gain(data, (normal_deg, offset), (-20., 20.))
