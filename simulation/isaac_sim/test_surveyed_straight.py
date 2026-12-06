"""Check the inverted scanner's geometry without starting PhysX."""
import math
import unittest

import numpy as np

from surveyed_straight import SurveyWalls


class SurveyGeometryTest(unittest.TestCase):
    def setUp(self):
        self.walls = SurveyWalls(dict(right_wall_profile_m=[[0, 1], [1, 1]],
                                      right_wall_normal_profile_deg=[[0, -90], [1, -90]]), 5, True)

    def test_inverted_beams_and_view(self):
        native_beams = np.radians([-90., 0., 90., 91.])
        left, front, right, outside = self.walls.scan((0., 0., 0.), -native_beams)
        self.assertGreater(left, 6.)  # Outside the six-metre measurement range.
        self.assertAlmostEqual(front, 5.)
        self.assertAlmostEqual(right, 1.)
        self.assertTrue(math.isinf(outside))

    def test_forward_mount_during_yaw(self):
        yaw = .1
        right, = self.walls.scan((0., 0., math.degrees(yaw)), np.array([-math.pi / 2]))
        self.assertAlmostEqual(right, (1. + .275 * math.sin(yaw)) / math.cos(yaw))


if __name__ == "__main__":
    unittest.main()
