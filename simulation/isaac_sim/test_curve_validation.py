import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import curve_validation as cv
import curve_log_match as field
import curve_controller_replay
from course_evidence import review_snapshot
from night_review_api import IncompleteReview
import night_report
import overnight_review
import parallel_overnight
from night_plan import validate_plan


class ValidationTest(TestCase):
    def test_fixed_reservation_and_launch(self):
        for fields in (
            {"task_id": "straight_course"},
            {"task_id": "high_rpm_f405"},
            {"task_id": "curve_tracking", "follow_up_tasks": ["straight_course"]},
        ):
            with self.assertRaises(ValueError):
                validate_plan(dict(fields, search_engine="fixed"))
        with TemporaryDirectory() as temp:
            root = Path(temp)
            plan = root / "night-plan.json"
            plan.write_text(json.dumps(dict(task_id="curve_tracking", search_engine="fixed")))
            until = datetime.now(timezone.utc) + timedelta(hours=1)
            args = [
                "night",
                "--night-plan",
                str(plan),
                "--output",
                str(root / "run"),
                "--until",
                until.isoformat(),
            ]
            with (
                patch.object(sys, "argv", args),
                patch.dict(os.environ, {"DSD_LAB_PYTHON": "/mock-lab"}),
                patch.object(parallel_overnight.os, "execve", side_effect=SystemExit) as execute,
            ):
                with self.assertRaises(SystemExit):
                    parallel_overnight.main()
                self.assertIn("--validation", execute.call_args.args[1])
                plan.write_text('{"task_id":"curve_tracking"}')
                with self.assertRaises(SystemExit):
                    parallel_overnight.main()
                self.assertIn("--validation", execute.call_args.args[1])

    def test_lanes(self):
        cases = cv.build_cases()
        self.assertEqual(len(cases), 24)
        for repeat in range(4):
            keys = {(cv.route_for(case, repeat), case["friction"]) for case in cases}
            self.assertEqual(len(keys), 24)
        for case in cases:
            self.assertEqual({cv.route_for(case, i) for i in range(4)}, set(cv.ROUTES))

    def test_physical_plan_and_caps(self):
        for name, speed in zip(cv.ROUTES, (1.351, 1.398, 1.489, cv.CRUISE)):
            t = cv.path_planner.plan_from_dict(cv.plan_spec(name))
            self.assertAlmostEqual(max(t.v_grid), speed, places=3)
            straight = name == "straight_900"
            self.assertEqual(t.constraints.wheel_max_rpm, 1050 if straight else 500)
            if straight:
                self.assertGreater(sum(v >= cv.CRUISE * 0.99 for v in t.v_grid) * 0.01 / cv.CRUISE, 3.45)
            for arm in cv.ARMS:
                f = cv.make_follower(name, t, arm)
                self.assertTrue(f.cfg["curve_slowdown"])
                self.assertEqual(f.cfg["max_yaw_err_deg"], 15)
                self.assertEqual(f.cfg["max_pos_err_m"], 0.15)
                self.assertEqual(f.cfg["end_speed_tol_mps"], 0.05)
                f.start(cv.f405_pose([120.0, 230.0, math.pi / 2]))
                self.assertAlmostEqual(f.origin[2], 90.0)
                self.assertAlmostEqual(f._local(cv.f405_pose([120.0, 330.0, math.pi / 2]))[0], 0.1)
                with self.assertRaises(cv.TrajectoryStop):
                    f.update(0, cv.f405_pose([120.0, 390.0, math.pi / 2]))

    def test_complete_triples_only(self):
        def case(arm, lane, failed=False):
            return dict(
                arm=arm,
                lane=lane,
                repeat=0,
                route="straight_900",
                failed=failed,
                reason="settle_timeout" if failed else "",
                peak_wheel_rpm=1200 if failed else 940,
                xy_rms_mm=20 + lane,
                cross_rms_mm=2,
                cross_peak_mm=3,
                end_mm=5,
                odom_peak_mm=10,
                yaw_peak_deg=1,
                elapsed_s=8,
                min_scale=1,
                cruise_s=3.6,
            )

        rows = [case(a, 0) for a in cv.ARMS] + [case("current", 1), case("176", 1, True)]
        self.assertEqual(cv.compare(rows)["all"]["pairs"], 1)
        rows.append(case("177", 1))
        self.assertEqual(cv.candidate_pairs(rows)["straight_900"]["pairs"], 1)
        comparison = cv.compare(rows)
        group = comparison["all"]
        self.assertEqual((group["pairs"], group["common_success"]), (2, 1))
        self.assertEqual(group["arms"]["176"]["stops"], 1)
        self.assertEqual(group["arms"]["176"]["worst_rpm"], 1200)
        self.assertEqual(group["arms"]["current"]["xy_rms_mm"], 20)
        summary = dict(profile="f405_validation", comparison=comparison, status="completed", completed_runs=6)
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "summary.json").write_text(json.dumps(summary))
            with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
                overnight_review.review(root, None)
            with (
                patch.dict(os.environ, {"OPENAI_API_KEY": "mock"}),
                patch.object(overnight_review, "ask", return_value="ok") as ask,
            ):
                overnight_review.review(root, None)
                overnight_review.review(root, None)
                ask.assert_called_once()
                self.assertIn("176", ask.call_args.args[1])
                self.assertGreater(ask.call_args.kwargs["max_output_tokens"], 1800)
            with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
                night_report.generate(root, root / "report")
            page = (root / "report/index.html").read_text()
            for label in ("成功 1/2", "missing_key", "#176", "巡航維持時間"):
                self.assertIn(label, page)

    def test_resume_full_plan_and_sensor_contract(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            args = cv.SimpleNamespace(
                output=root,
                model_layers={"asset.usda": "test"},
                until=None,
                max_trials=2,
                usd=cv.ROUTE,
                library=cv.ROUTE,
                f405_library=cv.ROUTE,
            )
            seen = []

            def evaluate(arm):
                seen.append(arm)
                return [
                    dict(
                        lane=c["environment"],
                        route=c["preset"],
                        friction=c["friction"],
                        failed=True,
                        reason="settle_timeout",
                        trace=[],
                        peak_wheel_rpm=0,
                    )
                    for c in cases
                ]

            cases = cv.build_cases()
            cv.run(args, cases, evaluate)
            self.assertEqual(seen, ["current", "176"])
            cases = cv.build_cases()
            args.max_trials = None
            cv.run(args, cases, evaluate)
            self.assertEqual(len(seen), 12)
            result = json.loads((root / "summary.json").read_text())
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["completed_runs"], 288)
            self.assertEqual(result["conditions"]["drive_contact"], "cylinder")
            self.assertEqual(result["conditions"]["contact"], "original_odom_convex_hull")
            self.assertEqual(set(result["field_reproduction"]), set(cv.ROUTES[:-1]))
            for stats in result["field_reproduction"].values():
                self.assertEqual((stats["runs"], stats["arrivals"], stats["first1_runs"]), (24, 0, 0))
            with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
                night_report.generate(root, root / "report")
            self.assertIn("実機ログ再現は未確認", (root / "report/index.html").read_text())
            self.assertEqual(result["comparison"]["all"]["pairs"], 96)
            self.assertEqual(result["comparison"]["all"]["common_success"], 0)
            for mu in cv.FRICTIONS:
                groups = result["by_friction"][str(mu)]
                self.assertEqual(groups["eight"]["pairs"], 12)
                self.assertEqual(groups["straight_900"]["pairs"], 4)
            self.assertNotIn("end_mm", result["comparison"]["all"]["arms"]["176"])
            cases = cv.build_cases()
            cases[0]["friction"] = 0.99
            with self.assertRaises(ValueError):
                cv.run(args, cases, evaluate)

    def test_wheel_band_is_independent_of_body_speed(self):
        trajectory = cv.path_planner.plan_from_dict(cv.plan_spec("straight_900"))
        trace = []
        for frame in range(6):
            t = frame * cv.PERIOD
            trace.append(
                [
                    t,
                    t,
                    0,
                    0,
                    0,
                    0,
                    0,
                    0,
                    0,
                    0,
                    0,
                    0,
                    1,
                    cv.CRUISE,
                    cv.CRUISE,
                    900,
                    -900,
                    800 if frame == 2 else 900,
                    0,
                    0,
                    0,
                    0,
                    0,
                    0,
                ]
            )
        row = dict(trace=trace)
        cv.finish(row, trajectory)
        self.assertEqual(row["wheel_cruise_s"], 0.06)
        self.assertEqual(row["cruise_s"], 0.12)

    def test_grounded_profile_checks_outside_follower(self):
        self.assertEqual(cv.profile_stop([3500.0, 0, math.radians(10)], cv.PROFILE_SPEED_MPS), "")
        self.assertEqual(cv.profile_stop([3500.1, 0, 0], 0), "profile_travel")
        self.assertEqual(cv.profile_stop([0, 0, math.radians(-10.01)], 0), "profile_yaw")
        self.assertEqual(cv.profile_stop([0, 0, 0], cv.PROFILE_SPEED_MPS + 0.01), "profile_speed")

    def test_f405_feedback_and_truth_scoring_are_independent(self):
        from types import SimpleNamespace

        import numpy as np

        route = "eight_2.6"
        trajectory = cv.path_planner.plan_from_dict(cv.plan_spec(route))
        f = cv.make_follower(route, trajectory, "current")
        # Fixed 80 mm truth offset, independent 200 mm encoder jump at 20 ms.
        # Only the latter may trip the 150 mm follower guard.
        pose = np.array([[0.08, 0.0, 0.034, 0.0, 0.0, 0.0, 1.0]])
        view = SimpleNamespace(
            get_root_transforms=lambda: SimpleNamespace(cpu=lambda: SimpleNamespace(numpy=lambda: pose))
        )
        odom = SimpleNamespace(pose=np.zeros((1, 3)), speeds_mps=lambda: [0], counts=np.zeros((1, 3)))

        def step(target):
            odom.pose[0, 0] = 200.0

        (row,) = cv.measure(
            [dict(environment=0, preset=route, friction=0.35)],
            [f],
            odom,
            step,
            view,
            np.zeros((1, 3)),
            np.zeros((1, 3)),
            np.array([[1.0, 0.0]]),
            np.array([[0.0, 1.0]]),
            np.zeros(1),
            np.zeros(1, dtype=bool),
            [""],
            np.zeros(1),
            np.zeros(1),
            np.zeros(1),
            20,
            np.zeros((1, 3, 3)),
        )
        self.assertTrue(row["failed"])
        self.assertIn("position error", row["reason"])
        self.assertEqual(row["elapsed_s"], 0.02)
        self.assertGreater(row["guard"]["estimated_error_mm"], 150)
        self.assertEqual(cv.guard_summary([row])["position_stops"], 1)
        self.assertAlmostEqual(row["trace"][0][cv.TRACE.index("xy_mm")], 80.0)
        self.assertAlmostEqual(row["trace"][0][cv.TRACE.index("odom_x_m")], 0.0)
        self.assertEqual(len(row["trace"][0]), len(cv.TRACE))
        self.assertEqual(row["rest_truth_mm"], [80., 0.])

    def test_field_interpolation_excludes_stopped_tail_and_keeps_timeouts(self):
        names = ["t_s", "odom_x_m", "odom_y_m", "odom_yaw_deg", "speed_scale",
                 "wheel1_rpm", "wheel2_rpm", "wheel3_rpm"]
        actual = dict(end_s=.06, rest_lidar_mm_deg=[3., 4., 0.], samples=[
            [0, 0, 0, 0, 1, 0, 0, 0], [.06, 60, 0, 3, .94, 60, 60, 60]])
        row = dict(route="eight_2.6", failed=True, reason="position error", elapsed_s=.02,
                   trace=[[0, 0., 0., 0., 1., 0, 0, 0], [.02, .02, 0., 1., .98, 20, -20, 20]])
        match = field.match(row, actual, names)
        self.assertEqual((match["overlap_s"], match["xy_rms_mm"], match["wheel_abs_rms_rpm"]), (.02, 0, 0))
        self.assertFalse(match["reached_end"])
        self.assertNotIn("first1_xy_rms_mm", match)
        self.assertNotIn("end_estimate_mm", match)
        group = field.summarize([dict(row, field_match=match)])["eight_2.6"]
        self.assertNotIn("median_xy_rms_mm", group)
        row.update(elapsed_s=.08, reason="settle_timeout", rest_truth_mm=[0., 0.])
        row["trace"].extend([[.06, .06, 0, 3, .94, -60, 60, 60], [.08, .01, 0, 0, .8, 0, 0, 0]])
        match = field.match(row, actual, names)
        self.assertTrue(match["reached_end"])
        self.assertEqual((match["overlap_s"], match["xy_rms_mm"], match["sim_scale_min"]), (.06, 0, .8))
        self.assertEqual((match["rest_lidar_residual_mm"], match["end_estimate_mm"]), (5., 10.))
        with self.assertRaises(ValueError):
            field.match(dict(row, trace=row["trace"][::-1]), actual, names)

    def test_wheel_distance_uses_body_axes_and_signed_raw_counts(self):
        trace = [[0, 0, 0, 0, 90], [.02, 0, -.1, .2, 90]]
        result = cv.wheel_distances(trace, [-8192, -8192, 8192])
        self.assertEqual(result["expected"], [100., 200., 200.])
        self.assertEqual(result["measured"], [round(math.pi * 58, 2)] * 3)
        turn = cv.wheel_distances([[0, 0, 0, 0, 179], [.02, 0, 0, 0, -179]], [0, 0, 0])
        self.assertEqual(turn["expected"], [6.98, 2.79, -2.79])

    def test_original_rig_rejects_contact_substitution(self):
        import drive
        try:
            from pxr import Usd, UsdGeom, UsdPhysics
        except ImportError:
            self.skipTest("Requires an OpenUSD installation")
        if not drive.DEFAULT_ASSET.exists():
            self.skipTest("Requires the generated original curve rig")
        stage = Usd.Stage.CreateInMemory()
        root = UsdGeom.Xform.Define(stage, "/World/envs/env_00000/Robot").GetPrim()
        root.GetReferences().AddReference(str(drive.DEFAULT_ASSET))
        cases = [dict(environment=0)]
        self.assertEqual(len(cv.check_model(stage, drive.DEFAULT_ASSET, cases)), 10)
        cylinder = next(p for p in Usd.PrimRange(root) if p.GetTypeName() == "Cylinder"
                        and p.GetName() == "tread_collision")
        cylinder.GetAttribute("radius").Set(.035)
        with self.assertRaisesRegex(ValueError, "wheel contacts"):
            cv.check_model(stage, drive.DEFAULT_ASSET, cases)
        cylinder.SetActive(False)
        UsdPhysics.CollisionAPI.Apply(UsdGeom.Sphere.Define(stage, root.GetPath().AppendChild("replacement")).GetPrim())
        with self.assertRaisesRegex(ValueError, "wheel contacts"):
            cv.check_model(stage, drive.DEFAULT_ASSET, cases)

    def test_controller_replay_does_not_use_future_observations(self):
        pose0 = cv.f405_pose([0., 0., 0.])
        pose1 = cv.f405_pose([100., 0., 0.])
        recorded = {"vx_cmd": 0, "vy_cmd": 0, "omega_cmd": 0, "curve_speed_scale": 1}
        samples = [(0., pose0, recorded), (.021, pose1, recorded), (.04, pose1, recorded)]
        with patch.object(cv, "make_follower") as create:
            f = create.return_value
            f.done = False
            f.last = dict(recorded, pos_err_mm=3.)
            stats = curve_controller_replay.replay("eight_2.8", samples, .02)
            self.assertEqual([call.args[1] for call in f.update.call_args_list], [pose0, pose0, pose1])
            self.assertEqual(stats["steps"], 3)
            self.assertIsNone(stats["end_error_mm"])

    def test_incomplete_review_can_retry_and_keeps_both_events(self):
        snapshot = dict(status="running", profile="f405_validation", comparison={}, completed_runs=24)
        incomplete = IncompleteReview({"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}})
        with (TemporaryDirectory() as temp, patch.dict(os.environ, {"OPENAI_API_KEY": "mock"}),
              patch.object(overnight_review, "ask", side_effect=[incomplete, "ok"]) as api):
            folder = Path(temp)
            (folder / "summary.json").write_text(json.dumps(snapshot))
            for _ in range(3):
                overnight_review.review(folder, None)
            log = [json.loads(line) for line in (folder / "monitor.jsonl").read_text().splitlines()]
            self.assertEqual(len(log), 2)
            self.assertEqual(log[0]["api_incomplete_reason"], "max_output_tokens")
            self.assertEqual(log[1]["api"], "ok")
            self.assertEqual(api.call_count, 2)

    def test_review_separates_estimation_error_from_stop_distance(self):
        arm = dict(stops=1, guard={"median": {"estimated_error_mm": 152., "odom_mm": 222.}})
        group = dict(pairs=1, common_success=0, arms={"current": arm})
        summary = dict(profile="f405_validation", comparison={"eight_2.8": group},
                       by_friction={"0.45": {"eight": group}})
        evidence = review_snapshot(summary)
        row = evidence["comparison"]["eight_2.8"]["arms"]["current"]["guard"]["median"]
        self.assertEqual(row["f405_to_plan_stop_distance_mm"], 152.)
        self.assertEqual(row["f405_to_physx_distance_mm"], 222.)
        self.assertNotIn("guard", evidence["by_friction"]["0.45"]["eight"]["arms"]["current"])
        self.assertIn("odom_mm", arm["guard"]["median"])

    def test_diagnose_only_after_both_candidates_failed_all_eights(self):
        group = dict(pairs=24, arms={a: dict(stops=24) for a in cv.ARMS})
        snapshot = dict(status="running", profile="f405_validation", comparison={"eight_2.6": group})
        with (
            TemporaryDirectory() as temp,
            patch.object(overnight_review, "ask", return_value="diagnosis") as api,
        ):
            folder = Path(temp)
            self.assertIsNone(overnight_review.fixed_diagnostic(folder, snapshot, "mock"))
            snapshot["status"] = "completed"
            group["arms"]["177"]["stops"] = 23
            self.assertIsNone(overnight_review.fixed_diagnostic(folder, snapshot, "mock"))
            group["arms"]["177"]["stops"] = 24
            for _ in range(2):
                self.assertEqual(overnight_review.fixed_diagnostic(folder, snapshot, "mock")["api"], "ok")
            api.assert_called_once()
            self.assertEqual(api.call_args.kwargs["model"], "gpt-6.2-astra")
