import unittest

import numpy as np

from .home_landmark import HomeLandmark
from .scan_map import rotate


class HomeLandmarkTest(unittest.TestCase):
    def test_measures_pose_and_requires_both_faces(self):
        corner = np.array([-.35, -.34])
        distances = np.linspace(.09, .57, 41)
        lower = corner + np.column_stack((distances, np.zeros_like(distances)))
        upright = corner + np.column_stack((np.zeros_like(distances), distances))
        home = HomeLandmark(corner, 0., [.6, .6])
        actual = np.array([.94, -.02, 3.12])
        approximate = np.array([.971, -.009, 3.15])
        cloud = rotate(np.vstack([lower, upright]) - actual[:2], -actual[2])

        np.testing.assert_allclose(home.match(cloud, approximate), actual, atol=1e-8)
        self.assertIsNone(home.match(cloud[:len(lower)], approximate))
