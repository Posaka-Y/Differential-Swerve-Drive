"""Synthetic geometry and recording guard tests, independent of the private logs."""

import json
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tools.localization import f405_field_drift as fd
from tools.localization import f405_floor_check as floor

ANGLES = np.deg2rad(np.linspace(-135, 135, 1081))


def u_stop(x=0.0, y=0.0, yaw=0.0):
    """Three 1 m-wide frame faces, measured from a displaced +275 mm scanner."""
    rays = fd.unit(ANGLES + yaw)
    origin = np.array([x, y]) + fd.LASER_X * fd.unit(yaw)
    # Front at X=900, sides at Y=±500, in millimetres.
    with np.errstate(divide="ignore"):
        dist = (np.array([900, 500, -500]) - origin[[0, 1, 1]]) / rays[:, [0, 1, 1]]
    dist[dist <= 0] = np.inf
    ranges = np.min(dist, axis=1)
    ranges[(np.abs(ANGLES) > np.deg2rad(100)) | ~np.isfinite(ranges)] = 0
    return fd.Stop(0, None, ANGLES, np.tile(ranges / 1000, (24, 1)))


def record(stamp, **extra):
    data = {
        "id": "0x304",
        "boot": 1,
        "frame_epoch": 2,
        "config_revision": 5,
        "value": {"validity": 7, "x_mm": 0, "y_mm": 0, "yaw_deg": 0},
        "received_monotonic_s": stamp,
        "capture_us": stamp * 1e6,
    }
    data.update(extra)
    return json.dumps({"odom_rec": data})


class FieldDriftTest(unittest.TestCase):
    def test_only_observable_axis_is_corrected(self):
        a = fd.Plane(-math.pi / 2, 520, 30, 0)
        b = fd.Plane(-math.pi / 2 - 0.02, 490, 30, 0)
        delta = [1200, -10, 0.02]
        check = fd.wall_change(a, b, delta)
        self.assertAlmostEqual(check["error_mm"], -20)
        self.assertAlmostEqual(check["yaw_error_deg"], 0)
        np.testing.assert_allclose(fd.apply_wall(delta, a, b), [1200, -30, 0.02])

    def test_relative_body_motion_in_rotated_frame(self):
        delta, axial = fd.displacement(
            np.array([[300, 200, math.pi / 2], [300, 220, math.pi / 2], [280, 220, math.pi / 2]])
        )
        np.testing.assert_allclose(delta, [20, 20, 0], atol=1e-9)
        np.testing.assert_allclose(axial, [20, 0], atol=1e-9)

    def test_signs_lever_arm_and_rollover(self):
        step = fd.MM_PER_COUNT
        np.testing.assert_allclose(
            fd.replay_counts([[0, 0, 0], [-10, -20, 20]], np.zeros(2)), np.array([20, 10]) * step
        )
        np.testing.assert_allclose(
            fd.replay_counts([[0, 0, 0], [-200, -80, -80]], np.array([0, step])), 0, atol=1e-10
        )
        actual = fd.replay_counts([[2**31 - 1, 0, 0], [-(2**31), 0, 0]], np.zeros(2))
        np.testing.assert_allclose(actual, [0, -step])

    def test_wall_fit_mount_and_rejection(self):
        stop = u_stop()
        self.assertAlmostEqual(stop.wall(fd.FRONT, 9).distance, 900, places=5)
        self.assertIsNone(fd.fit_plane(ANGLES, stop.ranges[:4]))
        self.assertIsNone(fd.fit_plane(ANGLES, np.zeros_like(stop.ranges)))
        stop.ranges[12:] += 0.04
        self.assertIsNone(stop.wall(fd.FRONT, 9))

    def test_opposite_side_mask_and_score(self):
        a, b = u_stop(), u_stop(12, -19, 0.008)
        start, end = fd.masked_sides(a), fd.masked_sides(b)
        trial = np.array([60.0, 31.0, 0.008])
        check = fd.score_side(trial, start, end)
        self.assertAlmostEqual(check["before_mm"], 50, delta=1)
        self.assertAlmostEqual(check["gyro_mm"], 0, delta=1)
        self.assertAlmostEqual(check["gyro_shift_mm"][0], 0, delta=1)
        b.ranges[:, ANGLES > 0] = 0
        hidden = fd.masked_sides(b)
        np.testing.assert_array_equal(hidden[fd.RIGHT].points, end[fd.RIGHT].points)
        self.assertEqual(fd.score_side(trial, start, hidden), {"skip": "score_unavailable"})
        self.assertEqual(fd.score_side(trial, start, hidden, fd.LEFT), {"skip": "anchor_unavailable"})

    def test_pair_registration_independent_of_reported_pose(self):
        a, b = u_stop(), u_stop(7.0, -21.0, 0.006)
        b.pose = [9999.0, 300.0, -2.0]  # ignored
        check = fd.scan_closure(a, b)
        np.testing.assert_allclose(check["xy_mm"], [7.0, -21.0], atol=1)
        self.assertAlmostEqual(check["yaw_rad"], 0.006, delta=0.002)
        np.testing.assert_allclose(fd.three_faces(fd.panel_faces(a), fd.panel_faces(b)), [7, -21], atol=1)
        b.ranges[:] = 0
        self.assertIn("skip", fd.scan_closure(a, b))

    def test_clock_and_stationarity(self):
        t = np.arange(201) / 100
        p = np.c_[t, t * 1e6, t * 0, t * 0, t * 0]
        scans = [(x, np.ones(len(ANGLES))) for x in t[::3]]
        trial = fd.Trial([], p, np.array([]), ANGLES, scans)
        with self.assertRaisesRegex(ValueError, "short_rest"):
            trial.rest(0, 0.2)
        a, b = trial.rest(0, 0.75), trial.rest(1.25, 2)
        out, _, _ = trial.travel(a, b)
        self.assertEqual(out["streams"]["0x314"], {"samples": 0, "max_gap_ms": None})
        self.assertNotIn("count_check_mm", out)
        p[40, 2] = 3
        with self.assertRaisesRegex(ValueError, "not_stationary"):
            trial.rest(0, 0.75)
        p[100:, 1] += 120000
        with self.assertRaisesRegex(ValueError, "pose_gap"):
            trial.travel(a, b)

    def test_invalid_logs_rejected(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "manual.jsonl"
            for row, reason in [
                (record(0.01, boot=4), "generation_change"),
                (record(0.01, frame_epoch=3), "generation_change"),
                (record(0.01, value={"validity": 3}), "invalid_pose"),
                (record(0.01, capture_us=0), "invalid_time_or_data"),
            ]:
                path.write_text(record(0) + "\n" + row + "\n")
                with self.assertRaisesRegex(ValueError, reason):
                    fd.read_trial(path)
            path.write_text(record(0) + "\n" + record(0.01) + "\n")
            path.with_name("lidar.jsonl").write_text('{"event":"lidar_start","mount_inverted":false}\n')
            with self.assertRaisesRegex(ValueError, "unconfirmed_lidar_frame"):
                fd.read_trial(path)

    def test_config6_requires_explicit_choice_and_one_generation(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "rc.jsonl"
            path.write_text(record(0, config_revision=6) + "\n" + record(0.01, config_revision=6))
            with self.assertRaisesRegex(ValueError, "unconfirmed_revision"):
                fd.read_trial(path, odometry_only=True)
            self.assertEqual(len(fd.read_trial(path, odometry_only=True, expected_revision=6).poses), 2)
            path.write_text(record(0) + "\n" + record(0.01, config_revision=6))
            with self.assertRaisesRegex(ValueError, "generation_change"):
                fd.read_trial(path, odometry_only=True, expected_revision=6)
            path.write_text(record(0, config_revision=7) + "\n" + record(0.01, config_revision=7))
            with self.assertRaisesRegex(ValueError, "unconfirmed_revision"):
                fd.read_trial(path, odometry_only=True, expected_revision=7)

    def test_surveyed_stops_without_scans(self):
        t = np.arange(1001) / 100
        p = np.c_[t, t * 1e6, np.where((t > 3.5) & (t < 6), 1501, 0), t * 0, t * 0]
        events = [
            {"event": "float_step", "index": i, "t": at, "kind": kind, "seconds": 2}
            for i, (at, kind) in enumerate(
                [(0, "rest"), (2, "drive"), (4, "rest"), (6, "drive"), (8, "rest")]
            )
        ]
        events.append({"event": "float_profile_done"})
        trial = fd.Trial(events, p, np.array([]), ANGLES, [])
        marks = {
            "frame": "start_body_mm",
            "stops": {"4": {"xy_mm": [0, 4]}, "2": {"xy_mm": [1490, -3], "yaw_deg": 359.5}},
        }
        scores = floor.compare(trial, marks)
        self.assertEqual(scores["2"]["error_xy_mm"], [11, 3])
        self.assertEqual(scores["4"]["interval_error_xy_mm"], [-11, -7])
        self.assertAlmostEqual(scores["2"]["error_yaw_deg"], 0.5)
        self.assertIsNone(scores["4"]["error_yaw_deg"])
        marks["stops"]["2"]["xy_mm"] = [None, 1]
        with self.assertRaises(ValueError):
            floor.compare(trial, marks)
        marks["stops"] = {"1": {"xy_mm": [0, 0]}}
        with self.assertRaises(ValueError):
            floor.compare(trial, marks)

    def test_round_trip_windows(self):
        events = [{"event": "auto_origin", "t": 4}, {"event": "auto_leg_end", "leg": "out", "t": 8}]
        with self.assertRaises(ValueError):
            floor.windows(events)
        events.append({"event": "auto_done"})
        _, b = floor.windows(events)
        self.assertEqual(list(b), ["out"])
        events.insert(2, {"event": "auto_leg_end", "leg": "back", "t": 12})
        _, b = floor.windows(events)
        self.assertEqual(list(b), ["out", "back"])

    def test_summary_omits_missing_references_and_scales_body_x(self):
        trial = {
            "group": "blind",
            "out": {"walls": {"9": {"error_mm": -10, "longitudinal_mm": -1500}}},
            "back": {"skip": "short_rest"},
        }
        data = fd.summarize([trial, {"group": "blind", "skip": "duplicate"}], 0.995)
        self.assertEqual(data["completed"], 1)
        check = data["front_mm"]["blind"]
        self.assertEqual(check["back"], {"count": 0})
        np.testing.assert_allclose(check["out"]["mae_mm"], [10, 2.5])
        self.assertEqual(data["eight_right_to_left"]["count"], 0)

    def test_training_is_disjoint_and_complete(self):
        leg = {"walls": {"9": {"longitudinal_mm": -1500, "error_mm": -6}}}
        rows = [{"label": name, "sha256": name, "out": leg, "back": leg} for name in fd.TRAIN]
        self.assertAlmostEqual(fd.fit_scale(rows), 0.996)
        with self.assertRaises(ValueError):
            fd.fit_scale(rows + [rows[0]])
        rows[2]["sha256"] = rows[0]["sha256"]
        with self.assertRaises(ValueError):
            fd.fit_scale(rows)


if __name__ == "__main__":
    unittest.main()
