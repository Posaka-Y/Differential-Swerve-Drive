import unittest

import numpy as np

from tools.odom.survey_corridor import survey


class CorridorSurveyTest(unittest.TestCase):
    def test_shifted_center_with_rotated_mount_and_missing_frames(self):
        angles = np.deg2rad(np.linspace(-135, 135, 1081))
        jig, mount = (2., 3., 90.), (.275, -.10, -90.)
        origin = 3.275
        projection = np.sin(angles)
        with np.errstate(divide='ignore'):
            sample = np.where(projection < 0, .01-origin, 5.01-origin) / projection
        scans = np.tile(sample, (7, 1))
        scans[0, :541] = np.inf
        actual = survey(angles, scans, jig, mount, 90., (0., 5.), .12, 12.)
        self.assertEqual(actual['paired_scans'], 6)
        self.assertAlmostEqual(actual['width_m'], 5.)
        self.assertAlmostEqual(actual['center_offset_m'], 2.51)
        np.testing.assert_allclose(actual['laser_map_xy_m'], [2.10, 3.275])
        with self.assertRaisesRegex(ValueError, 'five scans'):
            survey(angles, scans[:5], jig, mount, 90., (0., 5.), .12, 12.)

    def test_diagonal_corridor_rejects_foreground_outside_gate(self):
        angles = np.deg2rad(np.linspace(135, -135, 1081))
        normal = np.deg2rad(37.)
        n = np.array([np.cos(normal), np.sin(normal)])
        jig = (1.2, -.4, -53.)
        origin = n @ jig[:2]
        low, high = origin-1., origin+1.5
        projection = np.cos(angles + np.deg2rad(jig[2]) - normal)
        with np.errstate(divide='ignore'):
            scan = np.where(projection < 0, -1., 1.5) / projection
        scan[abs(angles-np.pi/2) < .04] = .2
        r = survey(angles, np.tile(scan, (6, 1)), jig, (0., 0., 0.),
                   37., (low-.01, high+.01), .1, 12.)
        self.assertAlmostEqual(r['width_m'], high-low)
        self.assertAlmostEqual(r['center_offset_m'], .5*(low+high))
