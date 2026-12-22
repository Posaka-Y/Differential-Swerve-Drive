import unittest
from types import SimpleNamespace

import numpy as np

from tools.fullrate.trench_three_way import (
    DRIVE,
    MOUNT,
    NORTH,
    ROTOR_RATIO,
    RPM_TO_MPS,
    displacement,
    north_wall,
    rotor_track,
)


class TestThreeWay(unittest.TestCase):
    def test_moving_north_and_rotating(self):
        stamps = np.arange(30) * 0.025
        b = np.deg2rad(np.linspace(-135, 135, 1081))
        dt = 0.025 / 1440
        t = stamps[:, None] + dt * np.arange(len(b))
        yaw = -0.01 - 0.04 * t
        d = 2.2 - 1.3 * t
        with np.errstate(divide="ignore"):
            v = (d + MOUNT["xyz_m"][0] * np.sin(yaw)) / np.sin(b - yaw)
        times, y, theta, rms = north_wall((stamps, b, dt, v, 0.01, 30.0))
        np.testing.assert_allclose(y, NORTH - 2.2 + 1.3 * times, atol=1e-5)
        np.testing.assert_allclose(theta, -0.01 - 0.04 * times, atol=1e-5)
        self.assertLess(max(rms), 1e-5)
        stamps[10:] += 0.025
        with self.assertRaises(ValueError):
            north_wall((stamps, b, dt, v, 0.01, 30.0))

    def test_irregular_times(self):
        t = np.array([0.0, 0.01, 0.021, 0.03])
        np.testing.assert_allclose(
            displacement(t, np.ones(4), np.array([0.005, 0.025])), [0.0, 20.0]
        )
        with self.assertRaises(ValueError):
            displacement(t, np.ones(4), np.array([0.02, 0.04]))

    def test_rotor_unwrap_with_held_record(self):
        m = np.zeros((101, 15))
        m[:, 0] = np.arange(101)
        m[:, 1] = np.arange(101) // 5 + 1
        m[:, 2] = np.arange(101) % 5
        m[:, 5:7] = 1
        m[:, 13] = (8000 + m[:, 0] * 100) % 8192
        m[:, 14] = (200 - m[:, 0] * 100) % 8192
        m[40, 5] = 0
        m[40, 13] = 0
        run = SimpleNamespace(motors=[m], seq=np.arange(1, 22))
        t = np.arange(21) * 0.005
        distance = rotor_track(
            run, 0, t, np.full(21, -np.pi / 2), np.array([0.01, 0.09])
        )
        self.assertAlmostEqual(
            distance,
            8000 * DRIVE["drive_ratio"] * RPM_TO_MPS * 60000 / (8192 * ROTOR_RATIO),
        )
