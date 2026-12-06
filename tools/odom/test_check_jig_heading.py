import math
import unittest

from tools.odom.check_jig_heading import assess


def readings(angles):
    rows = []
    for i, angle in enumerate(angles):
        rad = math.radians(angle)
        for marker, x, y in [('B', .5 * math.cos(rad), .5 * math.sin(rad)), ('A', 0., 0.)]:
            rows.append(dict(placement=str(i), marker=marker, host_s=str(i), map_x_m=str(x), map_y_m=str(y)))
    return rows


class JigHeadingTest(unittest.TestCase):
    def test_wrap_and_uncertainty(self):
        report = assess(readings([-179.98, 179.99]), .5, .10, 170, 10, .02)
        self.assertEqual(report['status'], 'within')
        self.assertAlmostEqual(report['max_pairwise_placement_difference_deg'], .03)
        self.assertEqual(assess(readings([.09, .09]), .5, .1, 0, 0, .02)['status'], 'unresolved')
        self.assertEqual(assess(readings([.14, .16]), .5, .1, 0, 0, .02)['status'], 'exceeds')

    def test_incomplete_frame_and_wrong_spacing(self):
        with self.assertRaisesRegex(ValueError, 'simultaneous'):
            assess(readings([0, 0])[:-1], .5, .1, 0, 0, 0)
        with self.assertRaisesRegex(ValueError, 'spacing'):
            assess(readings([0, 0]), .4, .1, 0, 0, 0)

    def test_center_with_rotated_offset_and_joint_status(self):
        rows = readings([90, 90])
        # Markers at (0,0) and (0,.5), body midpoint offset (.2,.1).
        # At 90 degrees the chassis center lies at (.1,.05).
        def measure(target):
            return assess(rows, .5, .1, 90, 0, .02, target_xy_m=target,
                          midpoint_xy_m=(.2, .1), center_setup_bound_mm=.3)

        result = measure((.1, .05))
        self.assertEqual(result['pose_status'], 'within')
        self.assertAlmostEqual(result['placements'][0]['center']['peak_measured_mm'], 0.)
        self.assertGreater(result['center_bound_mm'], .4)
        self.assertEqual(measure((.105, .05))['pose_status'], 'unresolved')
        signed = measure((.102, .047))['placements'][0]['center']['mean_signed_map_xy_mm']
        self.assertAlmostEqual(signed[0], -2.)
        self.assertAlmostEqual(signed[1], 3.)
        result = measure((.11, .05))
        self.assertEqual(result['pose_status'], 'exceeds')
        self.assertEqual(result['status'], 'within')
        with self.assertRaisesRegex(ValueError, 'requires target'):
            assess(rows, .5, .1, 90, 0, .02, target_xy_m=(0, 0))
