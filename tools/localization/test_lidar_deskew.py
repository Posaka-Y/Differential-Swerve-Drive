"""CPU regression tests for first-beam projection and geometric detection."""
import math
import time
import unittest

import numpy as np

from tools.localization.lidar_deskew import (
    apply_self_mask, deskew_scan_to_base, detect_objects_deskewed,
)
from tools.localization.lidar_sim_benchmark import (
    ANGLE_MIN, ANGLE_STEP, DT, N, run_benchmark, synthetic_scan,
)


class TestLidarDeskew(unittest.TestCase):
    def test_motion_only_center_error(self):
        self.assertAlmostEqual((N - 1) * DT, 0.025)
        scene = {"ball": (1.2, -0.36), "basket": (1.5, 0.4)}
        ranges, wall = synthetic_scan(scene, 2., 1.5)
        for dt in (0., DT):
            found = detect_objects_deskewed(ranges, ANGLE_MIN, ANGLE_STEP, dt,
                                            2., 0., 1.5, background=wall)
            self.assertCountEqual([d["kind"] for d in found], list(scene))
            for d in found:
                error_mm = 1000 * math.dist((d["cx"], d["cy"]), scene[d["kind"]])
                if dt == 0.:
                    self.assertGreater(error_mm, 15.)
                else:
                    self.assertLess(error_mm, 2.)
                self.assertGreaterEqual(d["support_count"], 4)
                self.assertLess(d["rms"], 0.001)

    def test_self_mask(self):
        rays = [-3., -1., -0.5, -0.1, 0., 0.1, 0.5, 1., 2., 3.]
        ranges = np.array([1., 0.35, 0.25, 1., 2., 1., 0.36, np.inf, np.nan, 1.])
        original = ranges.copy()
        masked = apply_self_mask(ranges, rays, blocked_angle_ranges=[(-0.1, 0.1), (2.9, -2.9)])
        np.testing.assert_array_equal(ranges, original)
        np.testing.assert_array_equal(np.flatnonzero(~np.isnan(masked)), [6])
        self.assertEqual(masked[6], 0.36)

    def test_mount_and_invalid_beam_time(self):
        x, y, valid = deskew_scan_to_base([1., np.inf, 1., 0., -1., np.nan],
                                         math.pi / 2, 0., 0.01, 2., 1., 0.)
        np.testing.assert_array_equal(valid, [True, False, True, False, False, False])
        np.testing.assert_allclose(x[valid], [0.275, 0.315])
        np.testing.assert_allclose(y[valid], [-1., -0.98])
        self.assertTrue(np.all(np.isnan(x[~valid]) & np.isnan(y[~valid])))
        x, y, _ = deskew_scan_to_base([1.], math.pi / 2, 0., 0., 0., 0., 0.,
                                      lidar_xyz=(0., 0., 0.), lidar_rot=np.eye(3))
        np.testing.assert_allclose([x[0], y[0]], [0., 1.], atol=1e-12)

    def test_benchmark(self):
        start = time.perf_counter()
        rows = run_benchmark()
        self.assertLess(time.perf_counter() - start, 2.)
        self.assertEqual(rows, run_benchmark())
        for speed in (0.2, 2.):
            modes = {row["mode"]: row for row in rows if row["speed_mps"] == speed}
            for kind in ("ball", "basket"):
                self.assertEqual(modes["deskewed"][kind + "_pct"], 100.)
                key = kind + "_rms_mm"
                self.assertLess(modes["deskewed"][key], modes["raw"][key])


if __name__ == "__main__":
    unittest.main()
