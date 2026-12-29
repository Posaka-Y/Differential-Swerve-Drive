from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import course_pdca
from night_plan import freeze, read_plan
from night_resources import save
import parallel_overnight
import straight_course_night


class NightPlanTest(unittest.TestCase):

    def test_fixed_upper_pose_only_with_robust_screen(self):
        from night_plan import validate_plan
        base = {"task_id": "curve_tracking", "search_engine": "robust", "fw_ver": "cbc11e52"}
        plan = validate_plan(base | {"fixed_upper_deg_mm": [-200, -156, 120, 0]})
        self.assertEqual(plan["fixed_upper_deg_mm"], [-200, -156, 120, 0])
        for bad in ([-200, -156, 120], [-200, "low", 120, 0], None):
            with self.assertRaises(ValueError):
                validate_plan(base | {"fixed_upper_deg_mm": bad})
        with self.assertRaises(ValueError):
            validate_plan({"task_id": "curve_tracking", "search_engine": "fixed",
                           "fixed_upper_deg_mm": [-200, -156, 120, 0]})

    def test_plan_selects_runner_and_later_edits_leave_run_pinned(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            plan = root / "night-plan.json"
            output = root / "run"
            cutoff = datetime.now(timezone.utc) + timedelta(hours=1)
            args = ["night", "--night-plan", str(plan), "--output", str(output), "--until", cutoff.isoformat()]
            save(plan, {"task_id": "high_rpm_f405", "duration_minutes": 20})
            with (patch.object(sys, "argv", args), patch.dict(os.environ, {"DSD_LAB_PYTHON": "/mock-lab"}),
                  patch.object(parallel_overnight.os, "execve", side_effect=SystemExit) as execute):
                with self.assertRaises(SystemExit):
                    parallel_overnight.main()
                first_command = execute.call_args.args[1]
                save(plan, {"task_id": "straight_course", "duration_minutes": 60, "enabled": False})
                with self.assertRaises(SystemExit):
                    parallel_overnight.main()
            self.assertEqual(first_command, execute.call_args.args[1])
            self.assertTrue(first_command[1].endswith("lab_overnight.py"))
            manifest = json.loads((output / "run-manifest.json").read_text())
            self.assertEqual(manifest["task_id"], "high_rpm_f405")
            self.assertEqual(datetime.fromisoformat(manifest["deadline"]) -
                             datetime.fromisoformat(manifest["started_at"]), timedelta(minutes=20))

    def test_disabled_and_invalid_reservations(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            plan = root / "night-plan.json"
            save(plan, {"enabled": False})
            now = datetime.now(timezone.utc)
            with patch.object(course_pdca, "prepare_night") as build:
                manifest = freeze(root / "run", plan, now, now + timedelta(hours=1), build)
            self.assertFalse(manifest["enabled"])
            build.assert_not_called()
            save(plan, {"model_ver": "current"})
            with self.assertRaisesRegex(ValueError, "model_profile"):
                read_plan(plan)

    def test_pinned_model_distributions_reach_the_lab_runner(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            version = "123456789abc"
            model_dir = root / "model-refinement" / version
            model_dir.mkdir(parents=True)
            model = {"version": version, "accepted": "2026-12-07", "scope": {"drive_tag": "00000001"},
                     "artifact_sha256": {"usd": "one", "library": "two"},
                     "parameters": {
                         "friction": {"distribution": "uniform", "center": 0.6, "half_width": 0.05, "unit": "1"},
                         "steer_bias_deg": {"distribution": "uniform", "center": 0.4, "half_width": 0.2, "unit": "deg"},
                         "delay": {"distribution": "uniform", "center": 10, "half_width": 2, "unit": "ms"}}}
            save(model_dir / "model.json", model)
            config = {"usd": "asset", "library": "control", "f405_library": "f405"}
            hashes = {"asset": "one", "control": "two", "f405": "three"}
            plan = root / "night-plan.json"
            scope = {"site_id": "lab", "drive_tag": "00000001"}
            profile = {"scope": scope, "body": "test-body", "condition": {"rpm": 120}}
            save(root / "model-refinement" / "current.json",
                 {"profiles": [dict(profile, version=version)]})
            save(plan, {"model_ver": "current", "model_profile": profile})
            now = datetime.now(timezone.utc)
            folder = root / "run"
            with (patch.object(course_pdca, "simulation_inputs", return_value=(config, hashes)),
                  patch.object(straight_course_night, "simulation_inputs", return_value=(config, hashes))):
                manifest = freeze(folder, plan, now, now + timedelta(hours=1), course_pdca.prepare_night)
                self.assertEqual(manifest["model_ver"], version)
                self.assertEqual(manifest["fw_ver"], "00000001")
                self.assertEqual(manifest["applied_parameters"], ["friction", "steer_bias_deg"])
                scenarios = manifest["scenarios"]
                self.assertEqual(set(scenarios), {"explore", "validate", "fixed_holdout"})
                force = lambda phase: {row[0] for row in scenarios[phase]["conditions"]}
                self.assertTrue(force("explore").isdisjoint(force("validate")))
                self.assertEqual(scenarios["fixed_holdout"], straight_course_night.build_scenarios(
                    model["parameters"], 99)["fixed_holdout"])
                model["artifact_sha256"]["usd"] = "changed"
                save(model_dir / "model.json", model)
                save(plan, {"model_ver": "nominal"})
                self.assertEqual(freeze(folder, plan, now, now + timedelta(hours=2), course_pdca.prepare_night),
                                 json.loads((folder / "run-manifest.json").read_text()))

                def measure(directory, label, cases, config, **kwargs):
                    self.assertTrue(all(0.55 <= row["friction"] <= 0.65 for row in cases))
                    self.assertTrue(all(0.2 <= row["test_steer_bias_deg"] <= 0.6 for row in cases))
                    return [dict(row, failed=False, **dict.fromkeys(straight_course_night.METRICS, 0.1))
                            for row in cases]

                with patch("campaign.run_batch", side_effect=measure) as run:
                    straight_course_night.run(folder, 120, 0, True, run_manifest=manifest)
                self.assertEqual(run.call_count, 3)
                summary = json.loads((folder / "summary.json").read_text())
                self.assertEqual(summary["model_ver"], version)
                self.assertEqual(summary["completed_runs"], 6)
                with self.assertRaisesRegex(ValueError, "USD|usd SHA-256"):
                    course_pdca.prepare_night({"model_ver": version, "fw_ver": None}, root,
                                              root / "new-night", 22)

    def test_straight_course_chains_pdca_loop_and_follow_up_tasks(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            plan = root / "night-plan.json"
            output = root / "run"
            cutoff = datetime.now(timezone.utc) + timedelta(hours=2)
            save(plan, {"task_id": "straight_course", "follow_up_tasks": ["curve_tracking", "high_rpm_f405"], "duration_minutes": 120})
            self.assertEqual(read_plan(plan)["follow_up_tasks"], ["curve_tracking", "high_rpm_f405"])
            save(root / "bad-plan.json", {"task_id": "straight_course", "follow_up_tasks": ["straight_course"]})
            with self.assertRaisesRegex(ValueError, "follow_up_tasks"):
                read_plan(root / "bad-plan.json")
            args = ["night", "--night-plan", str(plan), "--output", str(output), "--until", cutoff.isoformat()]
            calls = []

            def fake_run(command, **kwargs):
                calls.append(command)

            with (patch.object(sys, "argv", args), patch.dict(os.environ, {"DSD_LAB_PYTHON": "/mock-lab"}),
                  patch.object(parallel_overnight.subprocess, "run", side_effect=fake_run)):
                parallel_overnight.main()
            self.assertEqual(len(calls), 4)
            self.assertTrue(calls[0][1].endswith("straight_course_night.py"))
            self.assertTrue(calls[1][1].endswith("course_pdca.py"))
            self.assertTrue(calls[2][1].endswith("lab_curve_night.py"))
            self.assertIn(str(output / "follow-up" / "curve_tracking"), calls[2])
            self.assertTrue(calls[3][1].endswith("lab_overnight.py"))
            self.assertIn(str(output / "follow-up" / "high_rpm_f405"), calls[3])


if __name__ == "__main__":
    unittest.main()
