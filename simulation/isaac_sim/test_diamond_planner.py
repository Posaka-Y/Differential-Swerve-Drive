"""Independent pose/angle reconstruction checks for the offline planner."""

import unittest

import numpy as np
from diamond_planner import PIVOTS, RADII, align_modules, solve


class DiamondTest(unittest.TestCase):
    def test_profile(self):
        for route in (
            [[0, 0, 0], [4, 0, 0]],
            [[0, 0, 179], [0, 0, -90]],
            [[0, 0, 90], [0.4, 0.1, 98], [0.63, 0.4, 110]],
        ):
            with self.subTest(route=route):
                plan = solve(route, 40.0)
                align_modules(plan, np.full(3, np.pi), 40.0)
                t, pose, angles, drive, steer = (
                    np.array(plan[k])
                    for k in (
                        "sample_t_s",
                        "pose_xy_rad",
                        "steering_rad",
                        "wheel_rpm",
                        "steer_rpm",
                    )
                )
                np.testing.assert_allclose(drive[[0, -1]], 0, atol=1e-8)
                np.testing.assert_allclose(
                    pose[[0, -1], :2], np.asarray(route)[[0, -1], :2], atol=1e-9
                )
                np.testing.assert_allclose(
                    np.exp(1j * pose[[0, -1], 2]),
                    np.exp(1j * np.deg2rad(np.asarray(route)[[0, -1], 2])),
                )
                # Reconstruct wheel centre velocity directly in the map frame.
                heading = np.exp(1j * pose[:, 2, None])
                centers = (
                    pose[:, 0, None]
                    + 1j * pose[:, 1, None]
                    + heading * (PIVOTS[:, 0] + 1j * PIVOTS[:, 1])
                )
                wheel_velocity = (
                    drive * RADII * (2 * np.pi / 60) * np.exp(1j * angles) * heading
                )
                np.testing.assert_allclose(
                    np.diff(centers, axis=0) / np.diff(t)[:, None],
                    (wheel_velocity[1:] + wheel_velocity[:-1]) / 2,
                    atol=0.001,
                )
                avg_steer = (
                    np.diff(angles, axis=0) / np.diff(t)[:, None] * 60 / (2 * np.pi)
                )
                # A C1 knot permits a jump in steering rate; verify by integration.
                integrated = np.sum(
                    (steer[1:] + steer[:-1]) / 2 * np.diff(t)[:, None], axis=0
                )
                np.testing.assert_allclose(
                    integrated,
                    np.sum(avg_steer * np.diff(t)[:, None], axis=0),
                    atol=0.12,
                )
                for sign in (1, -1):
                    self.assertLessEqual(
                        np.max(abs(sign * drive * 11 / 32 + steer * 11 / 8)), 40.000001
                    )
                self.assertLessEqual(plan["duration_s"], plan["fixed_shape_s"] + 1e-8)

    def test_hold_and_invalid(self):
        self.assertEqual(solve([[0, 0, 0], [0, 0, 360]], 20.0)["duration_s"], 0.0)
        for limit in (-1.0, float("nan")):
            with self.assertRaises(ValueError):
                solve([[0, 0, 0]], limit)


if __name__ == "__main__":
    unittest.main()
