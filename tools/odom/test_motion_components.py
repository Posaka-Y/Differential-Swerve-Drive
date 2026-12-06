import math
import unittest

from tools.odom.motion_components import analyze_can, summarize


class MotionComponentsTest(unittest.TestCase):
    def test_equal_endpoints_have_different_causes(self):
        yaw = math.radians(2.)
        x, y = math.cos(yaw), math.sin(yaw)
        tilted = summarize([(0, 0, yaw), (x, y, yaw)], 2.)
        sideways = summarize([(0, 0, 0), (x, y, 0)], 0.)
        self.assertAlmostEqual(tilted["net_left_m"], sideways["net_left_m"])
        self.assertAlmostEqual(tilted["initial_heading_contribution_m"], y)
        self.assertAlmostEqual(tilted["body_left_m"], 0)
        self.assertAlmostEqual(sideways["body_left_m"], y)

    def test_arc_reverse_and_pure_yaw(self):
        arc = summarize([(0, 0, 0), (1, 1, math.pi/2)], 0)
        self.assertAlmostEqual(arc["body_forward_m"], math.pi/2)
        self.assertAlmostEqual(arc["turning_contribution_m"], 1)
        self.assertAlmostEqual(arc["body_left_m"], 0)
        reverse = summarize([(0, 0, 0), (-1, 0, 0), (-1, 0, -math.pi/2)])
        self.assertAlmostEqual(reverse["body_forward_m"], -1)
        self.assertAlmostEqual(reverse["turn_deg"], -90)
        self.assertIsNone(reverse["initial_heading_contribution_m"])

    def test_course_anchor_does_not_cross_missing_frame(self):
        def frame(seq):
            return dict(id="0x304", boot=1, frame_epoch=2, config_revision=5,
                        capture_us=seq*10000, sequence=seq,
                        value=dict(validity=7, x_mm=seq*10, y_mm=0, yaw_deg=0))
        segments = analyze_can(map(frame, (1, 2, 4, 5)), 5.)
        self.assertEqual([s["samples"] for s in segments], [2, 2])
        self.assertIsNone(segments[1]["initial_heading_error_deg"])

    def test_short_losses_require_forward_sequence_time_and_same_valid_generation(self):
        def frame(seq, us):
            return dict(id="0x304", boot=1, frame_epoch=2, config_revision=3,
                        capture_us=us, sequence=seq, value=dict(validity=7,x_mm=0,y_mm=0,yaw_deg=0))
        before = frame(2**32-3, 0)
        after = frame(3, 60000)
        def accepted(row):
            return bool(analyze_can([before, row], allow_short_losses=True))
        self.assertTrue(accepted(after))
        self.assertFalse(analyze_can([before, after]))
        for change in [dict(sequence=4), dict(sequence=before['sequence']), dict(sequence=before['sequence']-1),
                       dict(capture_us=60001), dict(capture_us=0), dict(boot=2), dict(frame_epoch=3),
                       dict(config_revision=4), dict(value=dict(after['value'],validity=3))]:
            with self.subTest(change=change):
                self.assertFalse(accepted(dict(after, **change)))
