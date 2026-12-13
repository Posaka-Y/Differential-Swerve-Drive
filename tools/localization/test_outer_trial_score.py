"""Offline regression tests for the decimated end events and measured crossings."""

import unittest

import numpy as np

from tools.localization.outer_trial_score import (
    centered_speed,
    longest_span,
    position_hold,
    terminal_state,
)


class SpeedTest(unittest.TestCase):
    def test_speed_uses_distance_in_two_dimensions_and_full_windows(self):
        t = np.arange(101) / 100
        xy = np.column_stack([1200 * t, -1600 * t])
        for w in (0.1, 0.2):
            speed = centered_speed(t, xy, w)
            np.testing.assert_allclose(speed[10:-10], 2.0)
            self.assertTrue(np.isnan(speed[[0, -1]]).all())

    def test_gap_cannot_extend_an_observed_span(self):
        t = np.delete(np.arange(101) / 100, 50)
        xy = np.column_stack([2100 * t, np.zeros_like(t)])
        v = centered_speed(t, xy, 0.1)
        self.assertTrue(np.isnan(v[49:51]).all())
        i, j = longest_span(t, v >= 2)
        self.assertLess(t[j] - t[i], 0.42)
        self.assertIsNone(longest_span(t, v >= 3))
        with self.assertRaises(ValueError):
            centered_speed(t[::-1], xy, 0.1)

    def test_no_interpolation_at_threshold(self):
        t = np.array([0, 0.0101, 0.02, 0.03, 0.04, 0.051, 0.06, 0.069])
        self.assertEqual(longest_span(t, np.array([1, 1, 0, 0, 1, 1, 1, 0], bool)), (4, 6))


class SettleTest(unittest.TestCase):
    def status(self, err, elapsed, **overrides):
        last = {"t": elapsed, "pos_err_mm": err, "yaw_err_deg": -0.096, "settling": True, "done": True}
        last.update(overrides)
        trace = [dict(last, t=t, done=False) for t in np.arange(0.0, elapsed, 0.05)]
        return terminal_state(trace, last, {})

    def test_decimated_first_settling_sample(self):
        self.assertEqual(self.status(6.86, 0.96), "timeout")
        self.assertEqual(self.status(5.12, 0.84), "settled")
        self.assertEqual(self.status(5.0, 0.98, yaw_err_deg=0.821), "timeout")
        self.assertEqual(self.status(6.0, 0.96), "unknown")
        self.assertEqual(self.status(6.86, 0.96, settling=False), "unknown")
        self.assertEqual(terminal_state([], None, {}), "no_end_event")

    def test_final_good_sample_does_not_prove_continuous_hold(self):
        def pose(x):
            return {"odom_rec": {"id": "0x304", "value": {"x_mm": x, "y_mm": 0.0}}}

        rows = [
            pose(10.0),
            {"event": "float_step", "index": 1},
            pose(16.1),
            {"input": {}, "t": 0.94},
            pose(15.9),
            {"input": {}, "t": 0.96},
            pose(14.87),
            {"event": "trajectory_step_end", "pos_err_mm": 4.87, "t": 1.0, "settling": True},
            {"input": {}, "t": 1.0},
        ]
        self.assertAlmostEqual(position_hold(rows, {})["position_hold_ms"], 40.0)
