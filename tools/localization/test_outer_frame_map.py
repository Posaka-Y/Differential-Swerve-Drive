"""Synthetic timber rectangles and dropout tests, no robot or real log required."""

import json
import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from tools.localization.core import rotate
from tools.localization.outer_cycle_score import stop_pose
from tools.localization.outer_frame_map import MOUNT, level_scans, observe, segments
from tools.localization.scan_map import scan_frames
from tools.localization.timber_lines import TimberLineMatcher

BEAMS = np.linspace(-0.75 * np.pi, 0.75 * np.pi, 1081)
SIZE = (7.0, 3.5)


def rays(x, y, yaw, sides_only=False):
    laser = np.array((x, y)) + rotate(MOUNT, yaw)
    direction = np.stack([np.cos(BEAMS + yaw), np.sin(BEAMS + yaw)], axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        d = (np.sign(direction) * (0.5 * np.array(SIZE)) - laser) / direction
    d[np.abs(direction) < 1e-8] = np.inf
    if sides_only:
        d[:, 0] = np.inf
    return d.min(axis=1)


class OuterMapTest(unittest.TestCase):
    def test_near_pose_is_in_chassis_frame(self):
        truth = np.array([2.3, 0.17, math.radians(-1.0)])
        obs = observe([rays(*truth)], BEAMS)
        np.testing.assert_allclose(obs.poses(SIZE)[0], truth, atol=0.002)
        self.assertAlmostEqual(obs.separation(1)[0], SIZE[1], delta=0.002)
        TimberLineMatcher(segments(SIZE))

    def test_rotation_through_quadrants_and_batch_boundary(self):
        yaw = np.linspace(0.0, math.pi, 257)
        r = np.array([rays(1.0, 0.1, a) for a in yaw])
        r[190:194, :] = -1.0
        obs = observe(r, BEAMS)
        self.assertTrue(np.isnan(obs.poses(SIZE)[190:194]).all())
        ok = np.isfinite(obs.yaw)
        np.testing.assert_allclose(obs.yaw[ok], yaw[ok], atol=0.002)
        self.assertAlmostEqual(np.median(obs.separation(0)), SIZE[0], delta=0.003)

    def test_unknown_longitudinal_position_is_not_filled(self):
        scan = rays(0.15, -0.1, 0.01, sides_only=True)
        scan[::51] = np.nan
        obs = observe([scan], BEAMS)
        p = obs.poses(SIZE)[0]
        self.assertTrue(np.isnan(p[0]))
        np.testing.assert_allclose(p[1:], [-0.1, 0.01], atol=0.002)
        # A coherent wall seen only far away may be a reflector behind the timber.
        far = observe([rays(0.0, 0.0, 0.0)], BEAMS)
        self.assertTrue(np.isnan(far.poses(SIZE)[0, 0]))

    def test_unreliable_rest_is_rejected(self):
        t = np.arange(76) / 40
        z = np.zeros((76, 3))
        z[38:, 0] = 0.012
        with self.assertRaises(ValueError):
            stop_pose(t, z, (0.0, 1.9))
        z[:, 0] = np.nan
        with self.assertRaises(ValueError):
            stop_pose(t, z, (0.0, 1.9))

    def test_inverted_raw_stream_and_partial_tail(self):
        with TemporaryDirectory() as td:
            p = Path(td)
            header = {
                "mount_inverted": True,
                "ranges_order": "raw_sensor",
                "range_min_mm": 23,
                "range_max_mm": 60000,
            }
            row = {
                "t": 1.0,
                "sensor_ms": 23,
                "angle_min_rad": BEAMS[0],
                "angle_increment_rad": math.pi / 720,
                "raw_ranges_mm": list(range(1200, 2281)),
            }
            short = dict(row, t=1.025, raw_ranges_mm=[10])
            (p / "lidar-raw.jsonl").write_text("\n".join(map(json.dumps, [header, row, short])))
            with level_scans(p).open() as src:
                self.assertEqual(json.loads(next(src))["ranges_frame"], "level_laser")
                frames = scan_frames(src, 1081, 0.0, 3.0)
            self.assertEqual(len(frames), 1)
            np.testing.assert_allclose(frames[0][1][[0, -1]], [2.28, 1.2])


if __name__ == "__main__":
    unittest.main()
