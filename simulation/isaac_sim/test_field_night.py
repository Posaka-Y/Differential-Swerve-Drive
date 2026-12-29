"""Tests for the one-night field workflow. No device, network, timers or GPU."""

import os
import sys
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import field_night as night
import field_review
import numpy as np
import parallel_overnight
from curve_drive_replay import sample
from field_alignment import AXES, EIGHTS, GATES, TRAIN, Run, reproduction_gate
from field_lab import BASE, contact_force, relative_trace
from night_plan import read_plan, validate_plan
from night_resources import save

PLAN = {
    "enabled": True,
    "task_id": "curve_tracking",
    "search_engine": "fixed",
    "field_alignment_on": "2026-12-14",
    "duration_minutes": 360,
}


class ReservationTest(unittest.TestCase):
    def test_one_date_only_and_disabled_stays_disabled(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "night-plan.json"
            save(p, PLAN)
            for d in (13, 14, 15):
                actual = read_plan(p, for_day=date(2026, 12, d))
                self.assertEqual(actual["task_id"], "field_alignment" if d == 14 else "curve_tracking")
                self.assertEqual(actual["search_engine"], "optuna" if d == 14 else "fixed")
            save(p, PLAN | {"enabled": False})
            self.assertFalse(read_plan(p, for_day=date(2026, 12, 14))["enabled"])
        for change in (
            {"field_alignment_on": "2026-02-29"},
            {"field_alignment_on": 14},
            {"search_engine": "llm"},
            {"follow_up_tasks": ["straight_course"]},
        ):
            with self.assertRaises(ValueError):
                validate_plan(PLAN | change)

    def test_timer_dispatch_and_review_use_same_manifest(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "night-plan.json"
            out = Path(tmp) / "out"
            deadline = datetime.now(UTC) + timedelta(hours=5)
            save(p, PLAN | {"field_alignment_on": deadline.date().isoformat()})
            args = ["night", "--night-plan", str(p), "--output", str(out), "--until", deadline.isoformat()]
            env = {"DSD_LAB_PYTHON": "/mock/lab", "OPENAI_API_KEY": "sentinel"}
            with (
                patch.object(sys, "argv", args),
                patch.dict(os.environ, env),
                patch.object(parallel_overnight.os, "execve", side_effect=SystemExit) as call,
            ):
                with self.assertRaises(SystemExit):
                    parallel_overnight.main()
                save(p, {"enabled": False})
                with self.assertRaises(SystemExit):
                    parallel_overnight.main()
                self.assertEqual(call.call_args_list[0], call.call_args_list[1])
                self.assertTrue(call.call_args.args[1][1].endswith("/field_night.py"))
                self.assertNotIn("OPENAI_API_KEY", call.call_args.args[2])
            self.assertEqual(night.read(out / "run-manifest.json")["diagnostic_model"], "gpt-6.3-astra")
            with patch.object(sys, "argv", args + ["--review"]), patch.object(field_review, "review") as call:
                parallel_overnight.main()
                call.assert_called_once_with(out, cutoff=False)


class PhysicsTests(unittest.TestCase):
    def test_frame_mapping_nonzero_start_heading(self):
        a = np.zeros((3, 26))
        a[:, 1:7] = [
            [5.0, 10.0, 179.0, 0.0, 0.0, 0.0],
            [5.0, 10.0, -179.0, 0.0, 0.0, 2.0],
            [5.0, 10.0, -178.0, 0.0, 0.0, 3.0],
        ]
        a[1, 1:3] += 1000 * np.array([np.cos(np.radians(89)), np.sin(np.radians(89))])
        a[2, 1:3] += 1000 * np.array([-np.sin(np.radians(89)), np.cos(np.radians(89))])
        a[:, 7:10] = [[100, 200, 300], [98, 201, 303], [102, 202, 301]]
        result = relative_trace(a)
        np.testing.assert_allclose(result[1, 1:4], [1000, 0, 2], atol=1e-8)
        np.testing.assert_allclose(result[2, 1:4], [0, 1000, 3], atol=1e-8)
        np.testing.assert_equal(result[1, 7:10], [-2, 1, 3])

    def test_traction_dissipates_and_vanishes_when_unloaded(self):
        v = np.array([-1.0, 0.5, 0.2, -0.06])
        normal = np.array([1.0, 0.0, -1.0, 4.0])
        f, g = contact_force(v, -v, np.ones(4), normal, 0.45, 0.02)
        self.assertTrue(np.all(f * v - g * v <= 0))
        self.assertTrue(np.all(np.abs(f) <= np.maximum(normal, 0) * 0.45))
        np.testing.assert_equal(f[1:3], 0)
        np.testing.assert_equal(g[1:3], 0)

    def test_vectorized_command_matches_recorded_segment_codec(self):
        times = np.array([-0.01, 0.0, 0.013, 0.039])
        values = np.random.default_rng(32).normal(size=(4, 3, 6))
        values[:, :, 0] = 20000
        t = np.array([0.0, 0.001, 0.013, 0.025, 0.035, 0.039, 0.10])
        run = Run("case", {}, times, values, [], 0, 0, None, None, {})
        np.testing.assert_allclose(run.command(t), [sample(times, values, x) for x in t], rtol=1e-6)
        with self.assertRaises(ValueError):
            run.command(np.array([-0.02]))

    def test_holdout_never_enters_objective(self):
        self.assertTrue(set(EIGHTS).isdisjoint(TRAIN + AXES))
        with_holdout = [{"trial": n, "valid": True, "full": True} for n in TRAIN + EIGHTS]
        self.assertEqual(night.loss(with_holdout, "drive", 100), 1e4)
        with_holdout[0]["valid"] = False
        self.assertEqual(night.loss(with_holdout[: len(TRAIN)], "drive", 100), 1e4)

    def test_gate_needs_both_modes_and_every_independent_trial(self):
        def group():
            return [
                {
                    "trial": n,
                    "valid": True,
                    "full": True,
                    "errors": dict.fromkeys(GATES, 0.0),
                    "field_terminal": "timeout",
                    "stop": {"arm": "current", "reason": "timeout"},
                }
                for n in EIGHTS
            ]

        rows = {"replay": group(), "feedback": group()}
        self.assertTrue(reproduction_gate(rows, True)["passed"])
        self.assertFalse(reproduction_gate(rows, False)["passed"])
        self.assertFalse(reproduction_gate({"feedback": group()}, True)["passed"])
        rows["feedback"][-1]["errors"]["end_mm"] = 130.0
        self.assertFalse(reproduction_gate(rows, True)["passed"])
        rows["feedback"] = group()
        rows["feedback"][0]["stop"]["reason"] = "settled"
        self.assertFalse(reproduction_gate(rows, True)["passed"])
        rows["feedback"] = group()
        rows["replay"][1]["errors"]["start_deg"] = float("nan")
        self.assertFalse(reproduction_gate(rows, True)["passed"])
        self.assertFalse(reproduction_gate({"replay": group(), "feedback": group()[:-1]}, True)["passed"])

    def test_candidate_metric_needs_common_completions(self):
        def arm():
            return [
                {
                    "trial": n,
                    "valid": True,
                    "full": True,
                    "tracking": {"truth_cross_rms_mm": 3.0, "rpm_peak": 300.0},
                    "stop": {"reason": "settled"},
                }
                for n in EIGHTS
            ]

        g = {k: arm() for k in ("current", "176", "177")}
        self.assertEqual(night.compare(g)["common"], list(EIGHTS))
        for row in g["177"]:
            row["tracking"] = None
        results = night.compare(g)
        self.assertEqual(results["common"], [])
        self.assertIsNone(results["arms"]["176"]["mean_cross_rms_mm"])
        g["177"].reverse()
        with self.assertRaises(ValueError):
            night.compare(g)


class NightReviewTest(unittest.TestCase):
    def test_aggregate_only_and_no_duplicate_call(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            state = {
                "status": "running",
                "completed_runs": 15,
                "phase": "drive",
                "triggers": ["plateau_drive"],
                "private": "/secret-location",
                "packets": "DO NOT SEND",
            }
            save(folder / "summary.json", state)
            with (
                patch.dict(os.environ, {"OPENAI_API_KEY": "mock"}),
                patch.object(field_review, "ask", return_value="OK") as api,
            ):
                field_review.review(folder)
                field_review.review(folder)
                self.assertEqual(
                    [a.kwargs["model"] for a in api.call_args_list], ["gpt-6.2-sol", "gpt-6.3-astra"]
                )
                self.assertNotIn("secret-location", str(api.call_args_list))
                self.assertNotIn("DO NOT SEND", str(api.call_args_list))
                save(folder / "summary.json", state | {"completed_runs": 20})
                field_review.review(folder)
                self.assertEqual(api.call_count, 3)
                diagnoses = night.read(folder / "field-diagnostic.json")
                self.assertEqual(len(diagnoses), 1)
                field_review.render(folder, state, [], diagnoses, False)
                self.assertIn("gpt-6.3-astra", (folder / "evidence.md").read_text())

    def test_missing_key_keeps_evidence(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch.dict(os.environ, {}, clear=True):
                field_review.review(folder, cutoff=True)
            self.assertEqual(night.read(folder / "monitor.jsonl")["api"], "missing_key")


class CampaignSafetyTests(unittest.TestCase):
    def make(self, root):
        now = datetime.now().astimezone()
        manifest = {
            "started_at": now.isoformat(),
            "deadline": (now + timedelta(hours=6)).isoformat(),
            "field_alignment_on": "2026-12-14",
            "seed": 732,
        }
        return night.Campaign(root, manifest)

    def test_elapsed_budget_never_launches_a_new_worker(self):
        with TemporaryDirectory() as tmp:
            c = self.make(Path(tmp))
            with self.assertRaises(night.BudgetReached):
                c.admit("done", night.time.time() - 1, 2.0)
            for name, h in (("axes", 1), ("drive", 2), ("encoder", 4), ("validation", 5), ("extra", 6)):
                self.assertAlmostEqual(c.until(name) - c.start, h * 3600)

    def test_noise_floor_keeps_the_baseline_when_tied(self):
        def ranked(vals):
            return night.select_retested([{"loss": v} for v in vals])

        base, decision = ranked([1.0, 0.97, 1.0, 0.98, 1.04, 0.97])
        self.assertFalse(decision["changed"])
        self.assertEqual(base["loss"], 1.0)
        best, decision = ranked([1.0, 0.83, 1.01, 0.8, 1.05, 0.81])
        self.assertTrue(decision["changed"])
        self.assertEqual(best["loss"], 0.81)
        bad, decision = ranked([1.0, 0.87, 1.01, 0.86, 1e4, 0.8])
        self.assertFalse(decision["changed"])
        self.assertEqual(bad["loss"], 1e4)

    def test_reject_candidate_before_gate_or_on_changed_physics(self):
        with TemporaryDirectory() as tmp:
            c = self.make(Path(tmp))
            lanes = [{"name": "cross20", "arm": "177", "params": BASE}]
            with self.assertRaisesRegex(ValueError, "before reproduction"):
                c.batch("bad", lanes, c.deadline, closed=True)
            c.state.update(gate={"passed": True}, frozen_model_sha256="wrong")
            save(c.out / "frozen-model.json", BASE)
            with self.assertRaisesRegex(ValueError, "frozen"):
                c.batch("bad", lanes, c.deadline, closed=True)

    def test_failed_gate_restricts_diagnostics_to_training(self):
        with TemporaryDirectory() as tmp:
            c = self.make(Path(tmp))
            with patch.object(c, "batch") as call, patch.object(c, "study") as study:
                c.extra(BASE, {"passed": False})
                call.assert_not_called()
                self.assertEqual(study.call_args.args[0], "residual")

    def test_optuna_restart_keeps_one_copy_of_each_observation(self):
        with TemporaryDirectory() as tmp:
            c = self.make(Path(tmp))
            c.state["rolling_hypothesis"] = {"candidate": {"toe1": 1.0, "toe2": 0.8, "toe3": 3.1}}

            def fake(label, lanes, until, **kwargs):
                return [
                    {
                        "valid": True,
                        "full": True,
                        "trial": lane["name"],
                        "drive_loss": 1.0,
                        "odom_loss": 2.0,
                        "wheel_rms_deg_rpm": [1.0, 5.0],
                        "encoder_rms_mm": [1.0, 2.0, 3.0],
                        "yaw_rms_deg": 1.0,
                    }
                    for lane in lanes
                ]

            with patch.object(c, "batch", side_effect=fake), patch.object(night, "LIMIT", 5):
                result = c.study("drive", BASE, 1e4)
                self.assertEqual(c.state["completed_trials"], 5)
                self.assertEqual(result["params"], BASE)
                self.assertFalse(c.state["studies"]["drive"]["retest"]["changed"])
            with patch.object(c, "batch") as call:
                self.assertEqual(c.study("drive", BASE, 1e4), result)
                call.assert_not_called()

    def test_controller_order_rotates_on_the_same_condition(self):
        with TemporaryDirectory() as tmp:
            c = self.make(Path(tmp))
            c.deadline = night.time.time() + 1500
            calls = []

            def simulate(label, lanes, until, *, closed):
                self.assertTrue(closed)
                calls.append(lanes)
                if len(calls) == 4:
                    raise night.BudgetReached(label)
                return [
                    {
                        "trial": lane["name"],
                        "valid": True,
                        "full": True,
                        "tracking": None,
                        "stop": {"reason": "timeout"},
                    }
                    for lane in lanes
                ]

            with patch.object(c, "batch", side_effect=simulate):
                c.extra(BASE, {"passed": True})
            self.assertEqual([group[0]["arm"] for group in calls[:3]], ["current", "176", "177"])
            for lanes in calls[:3]:
                self.assertEqual([lane["name"] for lane in lanes], list(EIGHTS))
                self.assertTrue(all(lane["params"] == BASE and lane["period_ms"] == 13 for lane in lanes))
            self.assertEqual(c.state["comparisons"][0]["common"], [])

    def test_term_exits_nonzero_to_unwind_worker(self):
        with self.assertRaises(SystemExit) as exit_status:
            night.interrupted(15, None)
        self.assertEqual(exit_status.exception.code, 143)

    def test_unexpected_missing_static_observation_blocks_comparison(self):
        group = [
            {
                "trial": n,
                "valid": True,
                "full": True,
                "errors": dict.fromkeys(GATES, 0.0),
                "field_terminal": "settled",
                "stop": {"arm": "current", "reason": "settled"},
            }
            for n in EIGHTS
        ]
        del group[0]["errors"]["wall_y_rms_mm"]
        verdict = reproduction_gate({"feedback": group, "replay": group}, True)
        self.assertFalse(verdict["passed"])
        self.assertTrue(any("wall_y_rms_mm" in issue for issue in verdict["issues"]))

    def test_external_model_failure_never_substitutes_another_model(self):
        with patch.object(field_review, "ask", side_effect=TimeoutError) as api:
            result = field_review.request("mock", "gpt-6.3-astra", {}, ["plateau_drive"])
        self.assertEqual(api.call_count, 1)
        self.assertEqual(result["api"], "TimeoutError")
        self.assertEqual(api.call_args.kwargs["model"], "gpt-6.3-astra")

    def test_worker_revision_changed_after_freeze(self):
        with TemporaryDirectory() as tmp:
            c = self.make(Path(tmp))
            file = c.out / "worker.py"
            file.write_text("first version")
            c.code_hashes[file] = night.digest(file)
            c.state.update(contract="pin", phase="axes")
            file.write_text("replacement")
            lanes = [{"name": "03-back", "params": BASE}]
            with (
                patch.object(night, "run_simulation") as execute,
                patch.object(night, "resource_check", return_value={}),
                self.assertRaisesRegex(ValueError, "worker source changed"),
            ):
                c.batch("axes-stock", lanes, c.deadline, rig="stock", duration=2.0)
            execute.assert_not_called()

    def test_feedback_does_not_accept_invalid_rest(self):
        group = [
            {
                "trial": n,
                "valid": True,
                "full": True,
                "errors": dict.fromkeys(GATES, 0.0),
                "field_terminal": "settled",
                "stop": {"arm": "current", "reason": "settled"},
            }
            for n in EIGHTS
        ]
        group[0]["stop"]["rest_fault"] = "profile_yaw"
        self.assertFalse(reproduction_gate({"feedback": group, "replay": group}, True)["passed"])

    def test_disabled_review_cannot_change_metrics_or_model(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            state = {
                "status": "completed",
                "completed_runs": 15,
                "phase": "complete",
                "triggers": ["reproduction_failed"],
                "decision": "diagnose_only",
            }
            save(folder / "summary.json", state)
            save(folder / "frozen-model.json", BASE)
            hashes = [night.digest(folder / file) for file in ("summary.json", "frozen-model.json")]
            with patch.dict(os.environ, {}, clear=True), patch.object(field_review, "ask") as api:
                field_review.review(folder, cutoff=True)
                api.assert_not_called()
            self.assertEqual(
                hashes, [night.digest(folder / file) for file in ("summary.json", "frozen-model.json")]
            )
            self.assertEqual(night.read(folder / "field-diagnostic.json")[0]["api"], "missing_key")
