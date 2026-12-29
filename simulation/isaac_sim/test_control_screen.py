"""Order, incomplete-run and controller selection tests. No devices or GPU needed."""

import json
import os
import sys
import unittest
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import field_review
import numpy as np
import parallel_overnight
from control_cases import (
    REFERENCE,
    controller_spec,
    layout,
    training_cases,
    validation_cases,
)
from control_metrics import geometry, lane_loss, metrics, paired, summarize
from control_screen import (
    aggregate,
    match_panel,
    recommendation,
    shortlist,
    split_results,
)
from field_alignment import REVIEW
from field_follow import FeedbackRun
from field_night import read, save
from night_plan import validate_plan

PLAN = {"task_id": "curve_tracking", "search_engine": "robust", "duration_minutes": 360, "fw_ver": "cbc11e52"}
ROUTE = read(REVIEW / "plans/cross20.json")


def trajectory(speed=1.04):
    spec = ROUTE["trajectory"]
    tr, _ = geometry(json.dumps(spec, sort_keys=True))
    end = round(np.ceil(tr.duration_s / speed * 100) / 100 + 0.06, 2)
    clock = np.arange(0, end + 0.001, 0.01)
    phase = np.minimum(tr.duration_s, clock * speed)
    trace = np.zeros((len(clock) + 300, 26))
    trace[:, 0] = np.arange(len(trace)) * 0.01
    path = np.array([[v.x_m, v.y_m] for v in (tr.sample(float(u)) for u in phase)])
    trace[: len(path), 1:3] = trace[: len(path), 4:6] = path * 1000
    status = {
        "motion_s": float(end),
        "phase": np.c_[clock, phase].tolist(),
        "reason": "settled",
        "terminal_error_mm": 0.0,
    }
    return trace, status, spec


def evaluate(trace, status, spec):
    return metrics({"setting": "base", "case": "left"}, trace, status, False, spec)


class ScreenMetrics(unittest.TestCase):
    def test_completion_is_not_a_speed_or_settling_pass(self):
        trace, stop, spec = trajectory()
        r = evaluate(trace, stop, spec)
        self.assertTrue(r["success"])
        self.assertLess(r["truth_exit_mm"], 1.0)
        self.assertLess(r["truth_cross_rms_mm"], 0.1)
        timeout = evaluate(trace, stop | {"reason": "timeout"}, spec)
        self.assertTrue(timeout["finished"])
        self.assertFalse(timeout["success"])
        self.assertGreater(lane_loss(timeout), lane_loss(r))
        self.assertFalse(evaluate(*trajectory(0.94))["both_fast"])
        trace[-210:, 1] += 40.0
        off = evaluate(trace, stop, spec)
        self.assertAlmostEqual(off["truth_end_mm"], 40.0)
        self.assertEqual(off["f405_end_mm"], 0.0)
        self.assertFalse(off["success"])

    def test_incomplete_run_has_no_end_score_and_cannot_win(self):
        trace, stop, spec = trajectory()
        stop.update(
            reason="trajectory follower: position error 152.2 mm exceeded 150 mm",
            phase=stop["phase"][:305],
            motion_s=3.04,
        )
        r = evaluate(trace, stop, spec)
        self.assertTrue(r["valid"])
        self.assertFalse(r["finished"])
        self.assertIsNone(r["crossings"][1]["truth_mps"])
        self.assertNotIn("truth_end_mm", r)
        self.assertEqual(r["f405_peak_mm"], 152.2)
        self.assertGreaterEqual(lane_loss(r), 20.0)
        self.assertEqual(summarize([r])["hard_stops"], 1)
        self.assertEqual(paired([r], [r])["truth_end_mm"], {"n": 0})

    def test_errors_rejected(self):
        a, s, q = trajectory()
        self.assertFalse(evaluate(a[:-50], s, q)["finished"])
        self.assertFalse(evaluate(a, s | {"rest_fault": "profile_yaw"}, q)["finished"])
        self.assertFalse(evaluate(a, s | {"reason": "running"}, q)["finished"])
        for c, value in [(23, 601.0), (4, float("nan")), (0, 0.0)]:
            modified = a.copy()
            modified[99, c] = value
            with self.assertRaises(ValueError):
                evaluate(modified, s, q)

    def test_both_measurements_must_reach_speed(self):
        a, s, q = trajectory()
        a[:, 4:6] *= 0.75
        r = evaluate(a, s, q)
        self.assertGreater(r["truth_slower_peak_mps"], 2.0)
        self.assertFalse(r["both_fast"])

    def test_held_pose_uses_last_received_sensor_value(self):
        a, s, q = trajectory()
        r = metrics({"case": "f", "setting": "ref", "pose_lag_ms": 20}, a, s, False, q)
        self.assertGreater(r["f405_peak_mm"], 35.0)
        self.assertLess(r["truth_peak_mm"], 0.1)


class ScreenDesign(unittest.TestCase):
    def test_plan_and_guard_preservation(self):
        old = json.dumps(ROUTE)
        ref = controller_spec(ROUTE, REFERENCE)
        alt = controller_spec(ROUTE, REFERENCE | {"kp_xy": 3.0}, True)
        self.assertEqual(old, json.dumps(ROUTE))
        for a, b in zip(ref["trajectory"]["waypoints"], alt["trajectory"]["waypoints"], strict=True):
            self.assertEqual(a["x_m"], b["x_m"])
            self.assertEqual(a["y_m"], -b["y_m"])
        self.assertEqual(ref["steps"], alt["steps"])
        self.assertEqual(ref["trajectory"]["constraints"], alt["trajectory"]["constraints"])
        self.assertEqual(ref["trajectory"]["follower"]["max_pos_err_m"], 0.15)
        for variation in (
            {"kp_xy": 6.0},
            {"kp_xy": True},
            {"kp_xy": float("nan")},
            {"end_settle_s": 0},
            {"max_pos_err_m": 0.25},
            {"v_cap_mps": 3.0},
        ):
            with self.assertRaises(ValueError):
                controller_spec(ROUTE, REFERENCE | variation)

    def test_heldout_and_mirror_pairs(self):
        a = validation_cases(313, 0)
        self.assertEqual(a, validation_cases(313, 0))
        self.assertNotEqual(a, validation_cases(313, 1))
        self.assertNotEqual(a, validation_cases(314, 0))
        self.assertTrue({r["case"] for r in a}.isdisjoint(r["case"] for r in training_cases()))
        for left, right in zip(a[::2], a[1::2], strict=True):
            self.assertEqual(left | {"case": right["case"], "mirrored": True}, right)
        self.assertEqual(len(a), 12)

    def test_panel_requires_each_configuration_in_the_same_lane(self):
        choices = {"base": REFERENCE, "kp3": REFERENCE | {"kp_xy": 3.0}}
        batches = []
        row = evaluate(*trajectory())
        for i in range(2):
            lanes = layout(validation_cases(317, 0), choices, i)
            rows = [row | {"case": l["case"], "setting": l["setting"]} for l in lanes]
            batches.append((lanes, rows))
        a = match_panel(batches, choices)
        result = aggregate(a)
        self.assertEqual(result["base"]["score"]["runs"], 24)
        self.assertEqual(result["kp3"]["vs_base"]["both_finished"], 24)
        self.assertFalse(recommendation(result))
        with self.assertRaises(ValueError):
            match_panel(batches[:1], choices)
        batches[1][0][0]["pose_lag_ms"] = 50
        with self.assertRaises(ValueError):
            match_panel(batches, choices)
        with self.assertRaises(ValueError):
            paired(a["base"], a["kp3"][:-1])
        with self.assertRaises(ValueError):
            split_results(*[batches[0][0], batches[0][1][::-1]])

    def test_shortlist_frozen_and_stops_ineligible(self):
        records = [
            {"number": i, "gains": REFERENCE | {"kp_xy": kp}, "score": {"loss": i, "hard_stops": int(i == 0)}}
            for i, kp in enumerate([4.0, 3.0, 5.0])
        ]
        choices = shortlist(records)
        self.assertEqual(set(choices), {"base", "kp3", "t2"})

    def test_input_lags_do_not_use_future_values(self):
        with TemporaryDirectory() as tmp, ExitStack() as stack:
            root = Path(tmp)
            save(root / "cross20.json", ROUTE)
            lanes = layout(
                [
                    {
                        "case": "case",
                        "params": {"delay_ms": 2},
                        "mirrored": False,
                        "period_ms": 10,
                        "pose_lag_ms": 10,
                        "wheel_lag_ms": 20,
                    }
                ],
                {"base": REFERENCE},
                0,
            )
            with patch("field_follow.Bridge"), patch("field_follow.Host") as ctor:
                host = ctor.return_value
                host.update.return_value = np.zeros((3, 4))
                sim = FeedbackRun(stack, lanes, root, 100)
                from types import SimpleNamespace

                for tick in range(31):
                    odom = SimpleNamespace(
                        pose=np.full((1, 3), tick), speeds_mps=lambda: np.array([0.0]), fault=[False]
                    )
                    sim.step(tick, np.zeros((1, 3, 4)), odom, np.full((1, 3, 3), tick))
                args = host.update.call_args.args
                self.assertEqual(args[2][0], 20)
                self.assertEqual(args[4][0, 0], 0)


class TimerTest(unittest.TestCase):
    def test_new_mode_never_replaces_existing_reproduction_task(self):
        self.assertEqual(validate_plan(PLAN)["search_engine"], "robust")
        for arg in (
            {"task_id": "high_rpm_f405"},
            {"fw_ver": "other"},
            {"follow_up_tasks": ["straight_course"]},
            {"field_alignment_on": "2026-12-14"},
            {"model_ver": "current"},
        ):
            with self.assertRaises(ValueError):
                validate_plan(PLAN | arg)
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "night-plan.json"
            save(p, PLAN)
            expiry = datetime.now(UTC) + timedelta(hours=4)
            args = ["night", "--night-plan", str(p), "--until", expiry.isoformat(), "--output", tmp]
            with (
                patch.object(sys, "argv", args),
                patch.dict(os.environ, {"DSD_LAB_PYTHON": "lab", "OPENAI_API_KEY": "key"}),
                patch.object(parallel_overnight.os, "execve", side_effect=SystemExit) as launch,
            ):
                with self.assertRaises(SystemExit):
                    parallel_overnight.main()
                self.assertTrue(launch.call_args.args[1][1].endswith("/control_screen.py"))
                self.assertNotIn("OPENAI_API_KEY", launch.call_args.args[2])
            manifest = read(Path(tmp) / "run-manifest.json")
            self.assertEqual(manifest["diagnostic_model"], "gpt-6.3-astra")
            self.assertEqual(manifest["review_model"], "gpt-6.2-sol")
            with patch.object(sys, "argv", args + ["--review"]), patch.object(field_review, "review") as review:
                parallel_overnight.main()
                review.assert_called_once()


class ReviewTest(unittest.TestCase):
    def test_robust_evidence_and_report_are_separate_from_reproduction(self):
        row = evaluate(*trajectory())
        result = aggregate({"base": [row], "kp3": [row]})
        state = {
            "status": "completed",
            "profile": "control_screen",
            "phase": "complete",
            "controllers": {"base": REFERENCE, "kp3": REFERENCE | {"kp_xy": 3.0}},
            "validation": result,
            "panels": 1,
            "private": "/machine-specific",
        }
        summary = field_review.evidence(state)
        self.assertNotIn("private", summary)
        with TemporaryDirectory() as name:
            folder = Path(name)
            field_review.control_report(folder, state, [], [], False)
            report = (folder / "evidence.md").read_text()
            self.assertIn("比較設定のSHA-256", report)
            self.assertIn("両直線速度達成1", report)
            with patch.object(field_review, "ask", return_value="OK") as ask:
                field_review.request("mock", "gpt-6.2-sol", summary, [])
                self.assertIn("制御設定を比較", ask.call_args.args[1])

    def test_expired_panel_never_promotes_partial_evidence(self):
        from control_screen import Screen

        end = datetime.now(UTC)
        manifest = {
            "started_at": (end - timedelta(hours=6)).isoformat(),
            "deadline": end.isoformat(),
            "seed": 123,
        }
        with TemporaryDirectory() as name:
            folder = Path(name)
            screen = Screen(folder, manifest)
            choices = {"base": REFERENCE, "kp3": REFERENCE | {"kp_xy": 3.0}}
            save(folder / "shortlist.json", choices)
            with patch.object(screen, "execute") as call:
                screen.confirm(choices)
                call.assert_not_called()
            self.assertEqual(screen.state["review_candidates"], [])
            self.assertEqual(screen.state["decision"], "insufficient_validation")
            save(folder / "shortlist.json", {"base": REFERENCE})
            with self.assertRaises(ValueError):
                screen.confirm(choices)

    def test_search_resume_freezes_inputs_before_confirmation(self):
        from control_screen import Screen

        start = datetime.now(UTC)
        m = {"started_at": start.isoformat(), "deadline": (start + timedelta(hours=6)).isoformat(), "seed": 125}
        result = evaluate(*trajectory())

        def run(label, cases, choices, rotation, until):
            lanes = layout(cases, choices, rotation)
            rows = [result | {"setting": l["setting"], "case": l["case"]} for l in lanes]
            return lanes, rows

        with TemporaryDirectory() as name:
            output = Path(name)
            c = Screen(output, m)
            with (
                patch.object(c, "execute", side_effect=run),
                patch("control_screen.MAX_GROUPS", 2),
                patch("control_screen.MAX_PANELS", 1),
            ):
                choices = c.search()
                self.assertEqual(c.state["completed_trials"], 12)
                c.confirm(choices)
                self.assertEqual(c.state["panels"], 1)
                self.assertEqual(c.state["validation"]["base"]["score"]["runs"], 48)
                self.assertFalse(c.state["review_candidates"])
                with patch.object(c, "execute") as call:
                    self.assertEqual(choices, c.search())
                    call.assert_not_called()
                    self.assertEqual(c.state["completed_trials"], 12)
