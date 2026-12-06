import unittest
from types import SimpleNamespace

import numpy as np

from route_timber import correction_timing, scan_input_timing, surrounding_axis_matches


class TimberTimingTest(unittest.TestCase):
    def test_receipt_gap_uses_edges_and_excludes_late_results(self):
        model = SimpleNamespace(normal=np.array([[1., 0.], [0., -1.]]))
        data = dict(odom_host_capture=[10.], route_end_s=1., scan_host_ready=[10.1, 10.6, 11.])
        replay = dict(face_ids=[[0, 1], [1], [0]], heading_observed=[False, False, True])
        report = correction_timing(model, replay, data, .05)
        self.assertEqual(report['x']['updates'], 1)
        self.assertAlmostEqual(report['x']['max_gap_s'], .85)
        self.assertAlmostEqual(report['y']['max_gap_s'], .5)
        self.assertEqual(report['heading']['max_gap_s'], 1.)

    def test_axis_brackets_follow_delivery_even_if_both_scans_already_finished(self):
        model = SimpleNamespace(normal=np.eye(2))
        data = dict(odom_host_capture=[10.], t=[.1, .2, .3], scan_host_ready=[10.2, 10.3, 10.4])
        replay = dict(face_ids=[[1], [], [0]])
        result = surrounding_axis_matches(model, ['end', 'side'], replay, data, .05, 10.35)
        self.assertIsNone(result['x']['previous'])
        self.assertEqual(result['x']['following']['capture_host_s'], 10.3)
        self.assertAlmostEqual(result['x']['following']['ready_host_s'], 10.45)
        self.assertEqual(result['y']['previous']['faces'], ['side'])
        self.assertIsNone(result['y']['following'])

    def test_recorded_availability_is_separate_from_match_delay(self):
        data = dict(t=[.1, .15, .25], odom_host_capture=[10.], scan_host_ready=[10.12, 10.16, 10.24])
        report = scan_input_timing(data)
        self.assertEqual(report['negative_age_count'], 1)
        self.assertAlmostEqual(report['end_spacing_ms']['max'], 100.)
        self.assertAlmostEqual(report['end_to_ready_ms']['median'], 10.)
        self.assertAlmostEqual(report['end_to_ready_ms']['min'], -10.)
