import math
import unittest

import numpy as np

from analyze_wall_patch import patch_points, rotation, wrap
from lidar_walls import fit_line


class WallPatchTest(unittest.TestCase):
    def test_fixed_patch_with_nonzero_laser_extrinsics(self):
        mount = (.2, .04, .1)
        start = (.1, -.2, .35)
        final = (1.1, -.1, .29)
        normal = np.array([0., -1.])
        original_points = np.column_stack([np.linspace(.2, 3, 700), np.full(700, -1.65)])

        def laser_position(pose):
            return np.asarray(pose[:2]) + rotation(pose[2]) @ mount[:2]

        world = original_points @ rotation(start[2] + mount[2]).T + laser_position(start)
        raw = (world - laser_position(final)) @ rotation(final[2] + mount[2])
        chosen, along = patch_points(raw, start, final, mount, normal, 1.65, .85, 1.65, .02)
        expected = (original_points[:, 0] >= .85) & (original_points[:, 0] < 1.65)
        np.testing.assert_allclose(along, original_points[expected, 0], atol=1e-12)
        final_angle, _, rms = fit_line(chosen)
        self.assertAlmostEqual(wrap(-90 - math.degrees(final_angle)), math.degrees(final[2] - start[2]))
        self.assertLess(rms, 1e-10)


if __name__ == '__main__':
    unittest.main()
