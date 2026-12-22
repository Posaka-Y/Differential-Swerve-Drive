"""Synthetic clocks and motion only."""

import math
import unittest

import numpy as np

from tools.localization.step1_replay import cv, delayed, motion, propagate, update


class ReplayTest(unittest.TestCase):
    def test_cv_rotates_body_velocity(self):
        p = cv(np.array([1.0, 2.0, math.pi / 2]), (1.0, 0.0, 0.0), 0.025)
        np.testing.assert_allclose(p, [1.0, 2.025, math.pi / 2])

    def test_partial_wall_preserves_tangent(self):
        p, P = update(np.zeros(3), np.eye(3), [0.12, 0.08, 2 * math.pi, 0.0, 1.0, 0.01])
        self.assertAlmostEqual(p[0], 0.0)
        self.assertAlmostEqual(P[0, 0], 1.0)
        self.assertGreater(p[1], 0.079)
        self.assertAlmostEqual(p[2], 0.0)

    def test_correction_replayed_only_after_delivery(self):
        raw = np.zeros((10, 14))
        raw[:, 0] = np.arange(10) * 0.01
        raw[:, 2:4] = 1.0
        data = {
            "states": raw.copy(),
            "raw": raw,
            "base": np.zeros((10, 3)),
            "fixes": np.array([[6, 0.025, 0.025, 0.04, 0.0, 0.0, 1.0, 0.01]]),
        }
        p = delayed(data, True)
        np.testing.assert_allclose(p[:, 0], raw[:, 0])
        np.testing.assert_allclose(p[:6, 1], 0.0)
        self.assertGreater(p[6, 1], 0.035)
        np.testing.assert_allclose(delayed(data, False)[:, 1], 0.0)
        data["fixes"][0, 1] = 0.08
        with self.assertRaises(ValueError):
            delayed(data, True)

    def test_gyro_lever_arm_and_se2(self):
        raw = np.zeros((2, 14))
        raw[1, 0] = 0.01
        raw[:, 9] = -1.0
        raw[:, 1] = 0.2
        poses, _ = motion(raw)
        np.testing.assert_allclose(poses[1], [0.0, 0.0, 0.01])
        p, P = propagate(
            np.array([0.0, 0.0, math.pi / 2]),
            np.eye(3),
            np.zeros(3),
            np.array([1.0, 0.0, 0.0]),
            1.0,
        )
        np.testing.assert_allclose(p, [0.0, 1.0, math.pi / 2], atol=1e-10)
        self.assertGreater(np.linalg.eigvalsh(P).min(), 0.0)

    def test_forecast_does_not_consume_samples_after_deadline(self):
        from tools.localization.step1_replay import METHODS, evaluate

        t = np.arange(30) * 0.01
        raw = np.zeros((30, 14))
        raw[:, 0] = t
        raw[:, 1] = 1.0
        states = np.zeros((30, 12))
        states[:, 0] = t
        states[:, 2] = t
        states[:, 5] = 1.0
        data = {
            "states": states,
            "raw": raw,
            "base": states[:, 1:4].copy(),
            "available": t + 0.002,
            "fixes": np.empty((0, 8)),
            "valid": ["odom_only"] * len(t),
            "lane": np.array([[0.188, 0.188, 0.0]]),
        }
        original = evaluate(data, data, "test")
        # At t=.188 the 25 ms prediction only has access through t=.163.
        self.assertAlmostEqual(original[1]["B"], 0.0)
        self.assertAlmostEqual(original[1]["A"], -28.0)
        self.assertAlmostEqual(original[1]["fixed25"], -3.0)
        raw[17:, 1] = 10.0
        states[17:, 2] = 10.0
        data["base"][17:, 1] = 10.0
        changed = evaluate(data, data, "test")
        for method in METHODS:
            self.assertEqual(changed[1][method], original[1][method])
        self.assertNotEqual(changed[0]["A"], original[0]["A"])
