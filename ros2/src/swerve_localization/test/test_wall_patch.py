import math
import unittest

import numpy as np

from analyze_wall_patch import compare_reference, fit_balanced, independent_headings, patch_points, rotation, wrap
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


    def test_independent_tape_measurement_and_uncertainty(self):
        ref = dict(separation_mm=500, reading_error_mm=1, stops={
            'start': dict(front_mm=100, rear_mm=100),
            'turn': dict(front_mm=100 + 500*math.sin(math.radians(2)), rear_mm=100)})
        got = independent_headings(ref)
        self.assertAlmostEqual(got['turn'][0], 2)
        report = dict(patches=[dict(complete=True, windows={'turn': dict(
            lidar_yaw_delta_deg=2.1, odom_yaw_delta_deg=.2)})])
        compare_reference(report, ref)
        self.assertAlmostEqual(report['patches'][0]['windows']['turn']['lidar_minus_reference_deg'], .1)
        self.assertAlmostEqual(report['patches'][0]['windows']['turn']['odom_minus_reference_deg'], -1.8)
        self.assertGreater(report['independent_reference']['turn']['reading_bound_deg'], .4)

    def test_gauge_crosses_wrap_and_bad_geometry_is_rejected(self):
        ref = dict(angular_error_deg=.1, stops={'start': {'yaw_deg': 179}, 'turn': {'yaw_deg': -179}})
        report = compare_reference(dict(patches=[]), ref)
        self.assertAlmostEqual(report['independent_reference']['turn']['yaw_delta_deg'], 2)
        with self.assertRaisesRegex(ValueError, 'spacing'):
            independent_headings(dict(separation_mm=500, reading_error_mm=1,
                                      stops={'start': dict(front_mm=0, rear_mm=0),
                                             'turn': dict(front_mm=501, rear_mm=0)}))


    def test_balanced_fit_is_invariant_to_duplicated_bin_returns(self):
        cloud = np.array([[i, -1 + .03 * (i == 0)] for i in range(8)])
        bins = np.arange(8)
        before = fit_balanced(cloud, bins)
        duplicated = np.repeat(cloud[:1], 100, axis=0)
        after = fit_balanced(np.vstack([cloud, duplicated]), np.r_[bins, np.zeros(100)])
        np.testing.assert_allclose(before, after, atol=1e-12)


if __name__ == '__main__':
    unittest.main()
