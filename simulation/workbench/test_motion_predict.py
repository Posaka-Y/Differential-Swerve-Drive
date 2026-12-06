"""Verify the prediction uses the hardware plans and the shared coordinate frame."""
import csv
import importlib.util
import json
import math
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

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

    def test_timed_map_sweep_completes_two_turns_and_returns(self):
        with tempfile.TemporaryDirectory() as temporary:
            for spin_direction, yaw in (("left", 720.0), ("right", -720.0)):
                for direction in ("forward", "backward"):
                    with self.subTest(spin_direction=spin_direction, direction=direction):
                        request = dict(mode="timed", motion="map_sweep", direction=direction, rpm=20,
                                       seconds=5, spin_direction=spin_direction)
                        result = predict(request, Path(temporary) / f"{spin_direction}-{direction}")
                        plan, _ = build_ground_plan(request)
                        self.assertEqual(result["outcome"], "completed")
                        self.assertAlmostEqual(result["duration_s"],
                                               sum(step["seconds"] for step in plan["steps"]), places=5)
                        metrics = result["metrics"]
                        self.assertLessEqual(abs(metrics["final_x_mm"]), 5.0)
                        self.assertLessEqual(abs(metrics["final_y_mm"]), 5.0)
                        self.assertAlmostEqual(metrics["final_yaw_deg"], yaw, delta=1.0)
                        with Path(result["paths"]["simulation-trace.csv"]).open(encoding="utf-8") as stream:
                            rows = list(csv.DictReader(stream))
                        reach = max(abs(float(row["x_mm"])) for row in rows)
                        self.assertAlmostEqual(reach, math.tau * 32.5 * 20 * 5 / 60, delta=1.0)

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

    def test_steer_offset_variation_overrides_model_and_validates_bounds(self):
        seen = []

        def fixture(_env, folder, _mode, _plan, _cap, _body, **kwargs):
            seen.append(kwargs)
            log = folder / "physx-runner.log"
            log.touch()
            with (folder / "simulation-trace.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(["time_s", "x_mm", "y_mm", "yaw_deg"])
                writer.writerow([0.0, 0.0, 0.0, 0.0])
                writer.writerow([1.0, 350.0, 5.8, 0.0])
            return dict(metrics=dict(final_x_mm=1.0, final_y_mm=0.2, final_yaw_deg=0.0,
                                     out_y_mm=5.8, out_max_abs_y_mm=5.8),
                        duration_s=1.0, stop=None, chassis_only=True, physics_step_ms=5,
                        usd_sha256="u", firmware_sha256="f"), log

        request = dict(mode="distance", motion="translate", direction="forward", rpm=20, distance_m=0.35)
        with (tempfile.TemporaryDirectory() as temporary,
              patch("motion_predict._physics_environment", return_value=([], [])),
              patch("motion_predict._run_physics", side_effect=fixture)):
            root = Path(temporary)
            for variation, angle in (("steer_offset_p050", 0.50), ("steer_offset_p096", 0.96),
                                     ("steer_offset_n096", -0.96)):
                with self.subTest(variation=variation):
                    result = predict(request, root / variation, variation=variation,
                                     model={"version": "v1", "steer_offset_deg": 5.0})
                    self.assertEqual(result["steer_offset_deg"], angle)
                    self.assertEqual(seen[-1], {"steer_offset_deg": angle})
                    report = Path(result["paths"]["simulation-prediction.json"])
                    self.assertEqual(json.loads(report.read_text())["steer_offset_deg"], angle)
            for angle in (-5.0, 0.0, 5.0):
                result = predict(request, root / "boundaries", model={"version": "v1", "steer_offset_deg": angle})
                self.assertEqual(result["steer_offset_deg"], angle)
                self.assertEqual(seen[-1], {"steer_offset_deg": angle})
            legacy = predict(request, root / "legacy", model={"version": "v0", "friction": 0.45})
            self.assertEqual(legacy["floor_friction"], 0.45)
            self.assertIsNone(legacy["steer_offset_deg"])
            self.assertEqual(seen[-1], {"friction": 0.45})

    def test_invalid_steer_offset_rejected_before_physics_lookup(self):
        request = dict(mode="distance", motion="translate", direction="forward", rpm=20, distance_m=0.35)
        with (tempfile.TemporaryDirectory() as temporary,
              patch("motion_predict._physics_environment") as environment):
            directory = Path(temporary) / "invalid"
            for angle in (5.1, -5.1, float("nan"), float("inf"), True, "0.96", 10**400):
                with self.subTest(angle=angle), self.assertRaisesRegex(ValueError, "斜行角オフセット"):
                    predict(request, directory, model={"version": "v1", "steer_offset_deg": angle})
            environment.assert_not_called()
            self.assertFalse(directory.exists())


class MotionPhysxTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("motion_physx", Path(__file__).with_name("motion_physx.py"))
        cls.worker = importlib.util.module_from_spec(spec)
        # The mechanics under test need neither the replay helpers nor their NumPy/Isaac dependencies.
        dependencies = {
            "ground_physx_replay": SimpleNamespace(ChassisOnly=Mock()),
            "right_wall_straight": SimpleNamespace(ParallelBridge=Mock(), RUNNER_DT=.01),
        }
        with patch.dict(sys.modules, dependencies), patch.object(sys, "path", sys.path[:]):
            spec.loader.exec_module(cls.worker)

    def test_worker_rejects_invalid_request_before_isaac_start(self):
        with tempfile.TemporaryDirectory() as temporary:
            request = Path(temporary) / "request.json"
            argv = ["motion_physx.py", str(request), "asset.usd", "control.so", temporary]
            with patch.object(sys, "argv", argv), patch.object(self.worker, "start_app") as start:
                for angle in (5.1, -5.1, float("nan"), float("inf"), True, "0.96", 10**400):
                    request.write_text(json.dumps({"plan": {}, "steer_offset_deg": angle}))
                    with self.subTest(angle=angle), self.assertRaisesRegex(ValueError, "steer_offset_deg"):
                        self.worker.main()
                start.assert_not_called()
        for raw, expected in ((None, 0.0), (-5, -5.0), (5, 5.0)):
            self.assertEqual(self.worker._validate_steer_offset(raw), expected)

    def test_worker_offsets_only_moving_translation_and_keeps_original_hold_decisions(self):
        for rpm, degrees, spin, offset, expected, hold in (
            (20, 0.0, False, .96, (20, .96, .2), True),
            (-20, 0.0, False, .96, (-20, .96, .2), True),
            (20, -.96, False, .96, (20, 0.0, 0.0), False),
            (0, 45.0, False, .96, (0, 45.0, 0.0), False),
            (20, 45.0, False, 0.0, (20, 45.0, 0.0), False),
            (20, 0.0, True, .96, None, False),
        ):
            with self.subTest(rpm=rpm, degrees=degrees, spin=spin, offset=offset):
                motion = self.worker.BenchMotion.__new__(self.worker.BenchMotion)
                motion.bench = Mock()
                motion.bench.plant.read_joints.return_value = tuple(range(9))
                motion.bridge = Mock()
                motion.yaw_feedback = Mock()
                motion.yaw_feedback.hold.return_value = .2
                motion.ticks = 0
                motion.steer_offset_deg = offset
                motion.pose = Mock()
                motion._steer(rpm, degrees, True, spin)
                if hold:
                    motion.yaw_feedback.hold.assert_called_once_with(0.0, .01, rpm, motion.pose)
                    motion.yaw_feedback.hold_release.assert_not_called()
                else:
                    motion.yaw_feedback.hold.assert_not_called()
                    motion.yaw_feedback.hold_release.assert_called_once_with()
                if spin:
                    motion.bridge.update.assert_not_called()
                    motion.bridge.lib.rc_spin_targets.assert_called_once()
                else:
                    motion.bridge.update.assert_called_once_with(expected, True, (0, 3, 6), (2, 5, 8))
                    motion.bridge.lib.rc_spin_targets.assert_not_called()

    def test_worker_outbound_endpoint_and_peak_exclude_other_phases(self):
        condition = dict(mode="distance", motion="translate", direction="forward", rpm=20, distance_m=.35)
        poses = {"out_setup": [(0, 19)], "out_neutral": [(0, 21)], "out": [(150, -7), (345, -5.74)],
                 "back_setup": [(346, 22)], "back_neutral": [(346, 23)], "back": [(5, 24)], "dwell_back": [(1, .8)]}
        for outcome, outbound in (("target", poses["out"]), ("timeout", [(150, -7)])):
            with self.subTest(outcome=outcome):
                motion = self.worker.BenchMotion.__new__(self.worker.BenchMotion)
                motion.yaw_feedback = Mock()
                motion.out_y_mm = motion.out_max_abs_y_mm = None
                motion._read = lambda: motion.pose
                motion._write = Mock()

                def phase(name, *_args, check=None, **_kwargs):
                    samples = outbound if name == "out" else poses[name]
                    for x, y in samples:
                        motion.pose = SimpleNamespace(x_mm=x, y_mm=y, yaw_deg=0)
                        if check and (stop := check(motion.pose)):
                            return stop
                    return None

                motion.phase = phase
                stop = self.worker.distance(motion, _plan(condition))
                metrics = motion.finish("guard_stop" if stop else "complete")
                self.assertEqual(metrics["out_max_abs_y_mm"], 7)
                if outcome == "target":
                    self.assertIsNone(stop)
                    self.assertEqual(metrics["out_y_mm"], -5.74)
                    self.assertEqual(metrics["final_y_mm"], .8)
                else:
                    self.assertEqual(stop, "距離脚の制限時間に到達")
                    self.assertNotIn("out_y_mm", metrics)

    def test_worker_timed_metrics_omit_outbound_keys(self):
        condition = dict(mode="timed", motion="translate", direction="forward", rpm=20, seconds=3)
        plan, cap = build_ground_plan(condition)
        motion = self.worker.BenchMotion.__new__(self.worker.BenchMotion)
        motion.ticks = 0
        motion.pose = SimpleNamespace(x_mm=0, y_mm=0, yaw_deg=0)
        motion.out_y_mm = motion.out_max_abs_y_mm = None
        motion.phase = Mock(return_value=None)
        motion._read = Mock(return_value=motion.pose)
        motion._write = Mock()
        self.assertIsNone(self.worker.timed(motion, plan, cap))
        self.assertEqual(motion.finish("complete"), dict(final_x_mm=0, final_y_mm=0, final_yaw_deg=0))

    def _timed_modes(self, condition):
        plan, cap = build_ground_plan(condition)
        motion = self.worker.BenchMotion.__new__(self.worker.BenchMotion)
        motion.ticks = 0
        motion.pose = SimpleNamespace(x_mm=0, y_mm=0, yaw_deg=0)
        motion.phase = Mock(return_value=None)
        self.assertIsNone(self.worker.timed(motion, plan, cap))
        return [(call.args[0], call.args[3], call.kwargs["spin"], call.kwargs["tracking"])
                for call in motion.phase.call_args_list]

    def test_worker_map_sweep_leaves_spin_mode_before_driving(self):
        for spin_direction in ("left", "right"):
            with self.subTest(spin_direction=spin_direction):
                modes = self._timed_modes(dict(mode="timed", motion="map_sweep", direction="forward",
                                               rpm=20, seconds=5, spin_direction=spin_direction))
                self.assertEqual(modes, [
                    ("spin_mode_dwell", 0.0, False, False), ("spin", 0.0, True, True),
                    ("rest", 0.0, True, False), ("steer", 0, False, True), ("drive", 0, False, True),
                    ("rest", 0.0, False, False),
                    ("spin_mode_dwell", 0.0, False, False), ("spin", 0.0, True, True),
                    ("rest", 0.0, True, False), ("steer", 0, False, True), ("drive", 0, False, True),
                    ("rest", 0.0, False, False),
                ])
                for index, (kind, *_rest) in enumerate(modes):
                    if kind == "drive":
                        self.assertEqual(modes[index - 1][:3], ("steer", 0, False))

    def test_worker_existing_spin_rest_keeps_spin_mode(self):
        modes = self._timed_modes(dict(mode="timed", motion="spin", direction="left", rpm=20, seconds=3))
        self.assertEqual(modes, [("spin_mode_dwell", 0.0, False, False), ("spin", 0.0, True, True),
                                 ("rest", 0.0, True, False)])


if __name__ == "__main__":
    unittest.main()
