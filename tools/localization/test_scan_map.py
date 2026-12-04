import unittest

import numpy as np

from .scan_map import ScanModel


class ScanModelTest(unittest.TestCase):
    def setUp(self):
        bearing = np.linspace(-.06, .06, 13)
        self.model = ScanModel(bearing, np.zeros(2))
        self.wall = 1 / np.cos(bearing)

    def accepted(self, ranges):
        points = self.model.coordinates(0., ranges, None)
        return points, self.model.localization_returns(ranges, points)

    def test_rejects_single_near_and_far_return_without_moving_wall(self):
        for offset in (-.06, .06):
            with self.subTest(offset=offset):
                ranges = self.wall.copy()
                ranges[6] += offset
                points, good = self.accepted(ranges)
                np.testing.assert_array_equal(np.flatnonzero(~good), [6])
                cloud, normals = self.model.cloud(ranges, points)
                self.assertEqual(len(cloud), 8)
                np.testing.assert_allclose(cloud[:, 0], 1.)
                np.testing.assert_allclose(abs(normals[:, 0]), 1.)
                self.assertEqual(points[6, 0], ranges[6])

    def test_keeps_two_adjacent_returns_and_points_at_a_corner(self):
        ranges = self.wall.copy()
        ranges[6:8] -= .06
        _, good = self.accepted(ranges)
        self.assertTrue(good.all())

        corner = self.wall.copy()
        bearing = self.model.bearing[:6]
        corner[:6] = 1 / (np.cos(bearing) - np.sin(bearing))
        _, good = self.accepted(corner)
        self.assertTrue(good.all())

    def test_missing_beam_prevents_fit_through_a_gap(self):
        ranges = self.wall.copy()
        ranges[4] = -1.
        ranges[6] -= .06
        _, good = self.accepted(ranges)
        np.testing.assert_array_equal(np.flatnonzero(~good), [4])
