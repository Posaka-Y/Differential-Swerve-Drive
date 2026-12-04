import unittest

import numpy as np

from .lidar_clearance import ClusteredClearance, segment_distance, wall_segment
from .scan_map import rotate


class ClusteredClearanceTest(unittest.TestCase):
    def setUp(self):
        self.guard = ClusteredClearance(.41)
        self.origin = np.zeros(3)
        self.centre = np.zeros(2)
        self.wall = np.array([[.65, -.06], [.65, -.03], [.65, 0],
                              [.65, .03], [.65, .06]])

    def update(self, stamp, points, beams, odom=None):
        return self.guard.update(stamp, np.asarray(points), np.asarray(beams),
                                 self.origin if odom is None else odom)

    def test_sparse_returns_need_confirmation_in_the_odometry_frame(self):
        self.update(1., self.wall, range(18, 23))
        points = np.vstack(([[.389, 0], [.389, .001], [.389, .002]], self.wall))
        beams = [5, 6, 7, 18, 19, 20, 21, 22]
        candidate = self.update(1.04, points, beams)
        clearance, raw = candidate.distances(self.centre)
        self.assertGreaterEqual(clearance, .41)
        self.assertAlmostEqual(raw, .389)

        moved = np.array([.01, -.004, .09])
        local = rotate(points - moved[:2], -moved[2])
        next_scan = self.update(1.08, local, beams, moved)
        clearance, raw = next_scan.distances(self.centre)
        self.assertLess(clearance, .41)
        self.assertAlmostEqual(clearance, raw)

    def test_close_single_return_stops_and_missing_history_is_conservative(self):
        self.update(1., self.wall, range(18, 23))
        for stamp, position in ((1.04, .365), (1.3, .389)):
            scan = self.update(stamp, [[position, 0]], [5])
            clearance, raw = scan.distances(self.centre)
            self.assertAlmostEqual(clearance, position)
            self.assertEqual(clearance, raw)

    def test_coherent_wall_is_immediate_and_fits_only_its_observed_extent(self):
        self.update(1., self.wall, range(18, 23))
        x = np.linspace(.45, .57, 7)
        line = np.column_stack((x, np.full(len(x), .40)))
        scan = self.update(1.04, line, range(7))
        self.assertTrue(np.all(scan.confirmed))
        self.assertEqual(len(scan.walls), 1)
        self.assertAlmostEqual(scan.distances(np.array([1., 0.]))[0], .40)
        self.assertGreater(scan.distances(np.array([.15, 0.]))[0], .41)
        self.assertIsNone(wall_segment(np.array([[.389, 0], [.389, .001], [.389, .002]])))

    def test_segments_cross_without_close_endpoints(self):
        self.assertEqual(segment_distance(np.array([0., 0.]), np.array([1., 0.]),
                                          np.array([.6, -.5]), np.array([.6, .5])), 0.)
        self.assertAlmostEqual(segment_distance(np.zeros(2), np.zeros(2),
                                               np.array([.6, -.5]), np.array([.6, .5])), .6)
