import unittest

import numpy as np

from . import truth as tr


class TruthTest(unittest.TestCase):
    def test_gyro_frame(self):
        data = {"gyro_z": np.array([0.2])}
        self.assertEqual(tr.base_gyro(data, {"gyro_frame": "imu_link"})[0], -0.2)
        self.assertEqual(tr.base_gyro(data, {"gyro_frame": "base_link"})[0], 0.2)
        with self.assertRaises(ValueError):
            tr.base_gyro(data, {})

    def test_motion(self):
        t = np.arange(100) * 0.025
        x, y = tr.RAYS.T
        with np.errstate(divide="ignore"):
            r = np.minimum(
                0.46 / abs(y), (2 - 0.1 * (t[:, None] + tr.DT)) / np.maximum(x, 0)
            )
        a = tr.estimate(t, r, t < 0.5)
        np.testing.assert_allclose(a["twist"][:, 0], 0.1, atol=0.001)
        self.assertTrue(a["valid"].all())
        r[:, abs(tr.ANGLE) < 30] = np.nan
        b = tr.estimate(t, r, t < 0.5)
        self.assertTrue(np.isnan(b["pose"][:, 0]).all())
        self.assertTrue((b["cov"][:, 0, 0] > 1e4).all())
        self.assertFalse(b["valid"].any())

    def test_mount_and_yaw(self):
        yaw = 0.018
        origin = tr.rotate([0.275, 0], yaw) + [0.1, 0.02]
        x, y = tr.rotate(tr.RAYS, yaw).T
        with np.errstate(divide="ignore"):
            r = np.minimum(
                (0.46 - np.sign(y) * origin[1]) / abs(y),
                (2 - origin[0]) / np.maximum(x, 0),
            )
        pose, cov, eig, _ = tr.fit(r[:, None] * tr.RAYS + [0.275, 0])
        np.testing.assert_allclose(pose, [-1.9, 0.02, yaw], atol=1e-6)
        self.assertTrue(eig.min() > 1)
        self.assertTrue(np.linalg.eigvalsh(cov).min() > 0)

    def test_gap(self):
        t = np.arange(40) * 0.025
        t[20:] += 0.2
        p = np.zeros((40, 3))
        p[20:, 0] = 1
        _, v = tr.smooth(t, p)
        np.testing.assert_allclose(v, 0, atol=1e-10)
        self.assertTrue(np.isnan(tr.sample([0.55], t, p[:, 0])).all())

    def test_polarity(self):
        meta = {
            "wheel_sign": [1, -1, -1],
            "front_local_deg": [-60, 60, 0],
            "position_deg": [60, 300, 180],
        }
        data = {
            "steer_rad": np.deg2rad([[-60, 60, 360]]),
            "wheel_rad_s": np.array([[1, -1, -1]]),
        }
        np.testing.assert_allclose(tr.drive_speed(data, meta), 0.0325)
