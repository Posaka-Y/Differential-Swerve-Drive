"""Offline V3 replay acceptance tests with the Jazzy Python environment."""

import time
import unittest

from dsd_ros2 import contract_msgs as cm
from tools.localization import v3_ros2_replay_harness as replay


class TestReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        start = time.perf_counter()
        cls.full = replay.localization(corridor=False)
        cls.partial = replay.localization(corridor=True)
        cls.fused = replay.fusion()
        cls.elapsed = time.perf_counter() - start

    def test_full_recovery(self):
        r = self.full
        self.assertEqual(r["mode"], cm.MODE_FULL)
        self.assertEqual((r["accepted"], r["correct_modes"]), (10, 10))
        self.assertAlmostEqual(r["initial_error_mm"], 100)
        self.assertLess(r["position_error_mm"], 5)
        self.assertLess(r["yaw_error_deg"], 0.1)
        self.assertTrue(r["passed"])

    def test_parallel_walls(self):
        r = self.partial
        self.assertEqual(r["mode"], cm.MODE_PARTIAL_WALL)
        self.assertEqual((r["accepted"], r["correct_modes"]), (10, 10))
        self.assertLess(r["max_along_drift_mm"], 1)
        self.assertLess(r["max_normal_mm"], 60)
        self.assertLess(r["max_yaw_deg"], 3)
        self.assertLess(r["normal_error_mm"], 5)
        self.assertLess(r["yaw_error_deg"], 0.1)
        self.assertTrue(r["passed"])

    def test_moving_fusion(self):
        r = self.fused
        self.assertTrue(r["lidar_only_start"])
        self.assertEqual(r["associated_frames"], 47)
        self.assertEqual(r["classified_frames"], 30)
        self.assertLess(r["max_position_error_mm"], 15)
        self.assertLess(r["max_velocity_error_mps"], 0.05)
        self.assertLess(r["rms_velocity_error_mps"], 0.02)
        self.assertTrue(r["passed"])

    def test_combined_runtime(self):
        self.assertLess(self.elapsed, 3.0)

    @unittest.skipUnless(replay.DEFAULT_MAP.is_file(), "optional outer-frame map unavailable")
    def test_outer_frame_grid(self):
        r = replay.map_compatibility(replay.DEFAULT_MAP)
        self.assertTrue(r["passed"], r)
        self.assertEqual(r["shape_yx"], [410, 758])


if __name__ == "__main__":
    unittest.main()
