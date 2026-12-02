"""Verify the prediction uses the hardware plans and the shared coordinate frame."""
import csv
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from distance_session import _plan
from ground_session import build_ground_plan
from motion_predict import predict


class MotionPredictTest(unittest.TestCase):
    def setUp(self):
        fake = patch("motion_predict._physics_environment", return_value=([], ["test fixture"]))
        self.addCleanup(fake.stop)
        fake.start()

    def test_timed_translation_direction_and_trace(self):
        unit = math.sqrt(0.5)
        directions = {
            "forward": (1, 0), "backward": (-1, 0),
            "left": (0, 1), "right": (0, -1),
            "forward_left": (unit, unit), "forward_right": (unit, -unit),
            "backward_left": (-unit, unit), "backward_right": (-unit, -unit),
        }
        distance = math.tau * 32.5 * 20 * 3 / 60
        with tempfile.TemporaryDirectory() as temporary:
            for direction, (x_factor, y_factor) in directions.items():
                with self.subTest(direction=direction):
                    directory = Path(temporary) / direction
                    request = dict(mode="timed", motion="translate", direction=direction, rpm=20, seconds=3)
                    result = predict(request, directory)
                    plan, cap = build_ground_plan(request)
                    self.assertEqual((result["plan"], result["wheel_cap_rpm"]), (plan, cap))
                    self.assertAlmostEqual(result["metrics"]["final_x_mm"], x_factor * distance, places=5)
                    self.assertAlmostEqual(result["metrics"]["final_y_mm"], y_factor * distance, places=5)
                    self.assertEqual(result["metrics"]["final_yaw_deg"], 0)
                    self.assertEqual(result["outcome"], "completed")
                    self.assertIn("物理モデル未使用", result["source"])
                    with Path(result["paths"]["simulation-trace.csv"]).open(encoding="utf-8") as stream:
                        rows = list(csv.DictReader(stream))
                    self.assertEqual(float(rows[-1]["x_mm"]), result["metrics"]["final_x_mm"])
                    self.assertEqual(float(rows[-1]["time_s"]), result["duration_s"])
                    self.assertLessEqual(len(result["trajectory"]), 140)
                    self.assertEqual(result["trajectory"][-1][1:4], list(result["metrics"].values()))
                    report_path = Path(result["paths"]["simulation-prediction.json"])
                    self.assertEqual(json.loads(report_path.read_text()), result)
                    self.assertEqual(result, predict(request, directory))

    def test_timed_spin_sign_and_nominal_yaw_guard(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = dict(mode="timed", motion="spin")
            left = predict(dict(base, direction="left", rpm=20, seconds=3), Path(temporary) / "left")
            self.assertEqual(left["metrics"], dict(final_x_mm=0, final_y_mm=0, final_yaw_deg=44.46))
            self.assertEqual(left["duration_s"], 5)
            self.assertEqual(left["outcome"], "completed")
            right = predict(dict(base, direction="right", rpm=40, seconds=20), Path(temporary) / "right")
            self.assertEqual(right["metrics"], dict(final_x_mm=0, final_y_mm=0, final_yaw_deg=-120))
            self.assertAlmostEqual(right["duration_s"], 0.15 + 120 / 31.2, places=5)
            self.assertEqual(right["outcome"], "stopped")

    def test_distance_uses_plan_and_ideal_return(self):
        with tempfile.TemporaryDirectory() as temporary:
            request = dict(mode="distance", motion="translate", direction="forward", rpm=20, distance_m=0.35)
            result = predict(request, temporary)
            self.assertEqual(result["plan"], _plan(request))
            self.assertEqual(result["metrics"], dict(final_x_mm=0, final_y_mm=0, final_yaw_deg=0))
            with Path(result["paths"]["simulation-trace.csv"]).open(encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(max(float(row["x_mm"]) for row in rows), 350)
            self.assertEqual(rows[-1]["phase"], "dwell_back")

    def test_configured_engine_failure_does_not_return_nominal_prediction(self):
        with tempfile.TemporaryDirectory() as temporary:
            request = dict(mode="timed", motion="spin", direction="left", rpm=20, seconds=2)
            with patch("motion_predict._physics_environment", return_value=([], [])):
                with patch("motion_predict._run_physics", side_effect=ValueError("engine failed")):
                    with self.assertRaisesRegex(ValueError, "engine failed"):
                        predict(request, temporary)
            self.assertFalse((Path(temporary) / "simulation-prediction.json").exists())

    def test_physical_series_resamples_and_keeps_endpoints(self):
        def fixture(_env, folder, _mode, _plan, _cap, _body):
            log = folder / "physx-runner.log"
            log.touch()
            with (folder / "simulation-trace.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["time_s", "x_mm", "y_mm", "yaw_deg"])
                writer.writerows((i / 100, i, -i, 0.0) for i in range(501))
            return dict(metrics=dict(final_x_mm=500, final_y_mm=-500, final_yaw_deg=0),
                        duration_s=5, stop=None, chassis_only=True, physics_step_ms=5,
                        usd_sha256="local-usd", firmware_sha256="local-core"), log

        with tempfile.TemporaryDirectory() as temporary:
            request = dict(mode="timed", motion="translate", direction="forward_right", rpm=20, seconds=3)
            with patch("motion_predict._physics_environment", return_value=([], [])):
                with patch("motion_predict._run_physics", side_effect=fixture):
                    result = predict(request, temporary)
            self.assertEqual(result["source"], "Isaac Sim / PhysX・CADモデル")
            self.assertEqual(len(result["trajectory"]), 140)
            self.assertEqual(result["trajectory"][0], [0, 0, 0, 0])
            self.assertEqual(result["trajectory"][-1], [5, 500, -500, 0])

    def test_invalid_plan_does_not_create_artifacts(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "invalid"
            with self.assertRaises(ValueError):
                predict(dict(mode="timed", motion="spin", direction="left", rpm=45, seconds=2), directory)
            self.assertFalse(directory.exists())


if __name__ == "__main__":
    unittest.main()
