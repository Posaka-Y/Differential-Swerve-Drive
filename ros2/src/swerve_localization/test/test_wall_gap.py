import unittest

import numpy as np

from analyze_wall_gap import sector_gap_mm


class WallGapTest(unittest.TestCase):
    def test_side_sector_projects_onto_lateral_axis(self):
        angles = np.deg2rad(np.linspace(-94, -86, 33))
        ranges = 1.65 / np.cos(angles + np.pi / 2)
        ranges[7:10] = 0.6
        self.assertAlmostEqual(sector_gap_mm(ranges, angles, -90, 3, 1.65, .1), 1650)

    def test_obscured_wall_is_not_reported_as_a_distance(self):
        angles = np.deg2rad(np.linspace(-94, -86, 33))
        ranges = np.ones(len(angles)) * .8
        self.assertIsNone(sector_gap_mm(ranges, angles, -90, 3, 1.65, .1))


if __name__ == '__main__':
    unittest.main()
