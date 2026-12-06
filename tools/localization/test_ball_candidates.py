import math
import unittest

import numpy as np

from .ball_candidates import detect_balls, without_ball_returns
from .core import Scan


class BallCandidatesTest(unittest.TestCase):
    def test_inverted_scan_finds_offset_ball_in_front_of_wall(self):
        angles = np.radians(np.linspace(90, -90, 721))
        center = np.array([.84, -.31])
        rays = np.column_stack((np.cos(angles), np.sin(angles)))
        along = rays @ center
        section_sq = .0398 * (.065 - .0398)
        discriminant = section_sq - (center @ center - along**2)
        hit = (along > 0) & (discriminant >= 0)
        ranges = np.full(len(angles), np.inf)
        forward = rays[:, 0] > .5
        ranges[forward] = 2. / rays[forward, 0]
        ranges[hit] = along[hit] - np.sqrt(discriminant[hit])
        scan = Scan(0., angles[0], angles[1]-angles[0], 0., .1, 6., ranges)
        found = detect_balls(scan, .0398, .065)
        self.assertEqual(len(found), 1)
        np.testing.assert_allclose(found[0].center, center, atol=.004)
        masked = without_ball_returns(scan, found)
        np.testing.assert_allclose(masked.ranges[~hit], scan.ranges[~hit])
        self.assertTrue(np.all(np.isinf(masked.ranges[hit])))
        self.assertEqual(detect_balls(scan, .0805, .065), [])

    def test_two_isolated_returns_do_not_make_a_ball(self):
        scan = Scan(0., -.1, math.radians(.25), 0., .1, 6., np.array([np.inf, 1., 1., np.nan]))
        self.assertEqual(detect_balls(scan, .0398, .065), [])
