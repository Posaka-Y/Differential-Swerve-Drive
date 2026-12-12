from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import course_pdca
from course_evidence import advise, repeatability
from night_optuna import OptunaSearch
from night_pdca import advance
from night_resources import save
import straight_course_night as runner
from test_course_pdca import course_result


class CoursePhase2Test(unittest.TestCase):
    def test_optuna_multi_parameter_resume(self):
        task = replace(course_pdca.COURSE_TASK, parameter_space={
            "gain": {"type": "continuous", "min": 0.1, "max": 0.6},
            "limit": {"type": "integer", "min": 2, "max": 8, "step": 2},
            "direction": {"type": "choice", "values": ("forward", "reverse")},
        })
        with TemporaryDirectory() as temp:
            db = Path(temp) / "optuna.db"
            first = OptunaSearch(db, task, 19)
            number, params = first.suggest()
            self.assertIsInstance(params["gain"], float)
            self.assertEqual(params["limit"] % 2, 0)
            task.validate_parameters(params)
            resumed = OptunaSearch(db, task, 19)
            self.assertEqual(resumed.suggest(), (number, params))
            resumed.observe({"trial_number": number}, -0.02)
            resumed.observe({"trial_number": number}, 0.5)
            continued = OptunaSearch(db, task, 19)
            self.assertEqual(continued.study.best_value, -0.02)
            next_number, next_params = continued.suggest()
            self.assertGreater(next_number, number)
            self.assertNotEqual(next_params, params)

    def test_failed_validation_continues_and_pending_moves_to_next_night(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            first, second = root / "first", root / "second"
            first.mkdir()
            second.mkdir()
            params = {f"reverse/{gain}": {"direction": "reverse", "lateral_gain_deg_per_m": gain}
                      for gain in (10, 15)}

            def propose(context, actions, rounds):
                _, choice = actions[0].split(":")
                return {"action": "explore", "choice": choice, "parameters": params[choice],
                        "hypothesis": "h", "prediction": "p"}

            def execute(context, path, plan):
                reject = plan["choice"] == "reverse/10" and plan["action"] == "validate"
                save(path / "summary.json", course_result(plan, worst_stop=0.02 if reject else 0.001))

            task = replace(course_pdca.COURSE_TASK, proposer=propose, runner=execute)
            for _ in range(3):
                state = advance(first, task, params, True, continue_validation=True)
            self.assertEqual(state["status"], "exploring")
            self.assertEqual([r["plan"]["action"] for r in state["rounds"]], ["explore", "validate", "explore"])
            self.assertFalse(state["rounds"][1]["evaluation"]["passed"])
            bedtime = advance(first, task, params, False, cutoff=True, continue_validation=True)
            self.assertEqual([r["plan"]["choice"] for r in bedtime["pending_validation"]], ["reverse/15"])
            recovered = advance(second, task, params, True, pending=bedtime["pending_validation"],
                                continue_validation=True)
            self.assertEqual(recovered["status"], "validated")
            self.assertEqual(recovered["rounds"][0]["plan"]["action"], "validate")

    def test_completed_validation_remains_pending_if_no_time_for_holdout(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            params = {"reverse/15": {"direction": "reverse", "lateral_gain_deg_per_m": 15}}
            plan = {"action": "explore", "choice": "reverse/15", "parameters": params["reverse/15"],
                    "hypothesis": "h", "prediction": "p"}
            pending = [{"plan": plan, "evaluation": {"passed": True}}]

            def execute(context, path, validation):
                save(path / "summary.json", course_result(validation))

            task = replace(course_pdca.COURSE_TASK, runner=execute)
            arguments = {"pending": pending, "continue_validation": True, "accept": lambda *args: None}
            advance(root, task, params, True, **arguments)
            cutoff = advance(root, task, params, False, cutoff=True, **arguments)
            self.assertEqual(cutoff["status"], "deadline_reached")
            self.assertEqual(cutoff["pending_validation"], pending)

    def test_one_gpu_batch_splits_three_arms_and_preserves_pairs(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)

            def measure(directory, label, cases, config, **kwargs):
                rows = [dict(row, environment=index, failed=False,
                             **dict.fromkeys(runner.METRICS, {"fixed_course": .025,
                                              "cross_track": .020, "probe": .015}[row["course_arm"]]))
                        for index, row in enumerate(cases)]
                save(directory / f"{label}-sim.json", {"cases": rows, "batch_seconds": 10})
                return rows

            with (patch.object(runner, "simulation_inputs", return_value=({}, {})),
                  patch("campaign.run_batch", side_effect=measure) as batch):
                runner.run(root, 120, 42, False, "reverse/15")
                runner.run(root, 120, 42, False, "reverse/15")
            batch.assert_called_once()
            cases = batch.call_args.args[2]
            self.assertEqual(len(cases), 36)
            self.assertTrue(all(len({row["scenario_id"] for row in cases[i:i+3]}) == 1
                                for i in range(0, 36, 3)))
            for arm in ("fixed_course", "cross_track", "probe"):
                result = json.loads((root / f"{arm}-sim.json").read_text())
                self.assertEqual(len(result["cases"]), 12)
                self.assertEqual({row["course_arm"] for row in result["cases"]}, {arm})
            summary = json.loads((root / "summary.json").read_text())
            self.assertEqual(summary["completed_runs"], 36)
            self.assertEqual(summary["paired_changes"]["cross_track/probe/-1"]["valid_pairs"], 12)
            self.assertAlmostEqual(summary["paired_changes"]["cross_track/probe/-1"]["mean_delta"]["peak_lateral_m"], -.005)

    def test_AA_repeatability_raises_passing_threshold(self):
        def rows(peak, identifier):
            return {"paired_conditions": [{"scenario_id": identifier, "direction": -1, "friction": 0.4,
                                           "injected_steer_deg": 0.,
                                           "measurements": {"cross_track": {"failed": False, "peak_lateral_m": peak}}}]}

        aa = repeatability(rows(.020, "explore/0"), rows(.023, "explore/0"))
        self.assertEqual(repeatability(rows(.020, "explore/0"), rows(.023, "validate/0")), {})
        floor = aa["reverse"]["cross_track"]["p95_abs_delta_m"]
        plan = {"action": "validate", "choice": "reverse/15"}
        measured = course_result(plan)
        self.assertTrue(course_pdca.evaluate(plan, measured)["passed"])
        self.assertFalse(course_pdca.evaluate(plan, measured, aa_noise_floor=floor)["passed"])

    def test_astra_only_diagnoses_plateau_or_repeated_validation_failure(self):
        for action, trigger in (("explore", "plateau"), ("validate", "repeated_validation_failure")):
            with self.subTest(trigger=trigger):
                response = Mock(return_value=json.dumps({"classification": "physical_model", "reason": "r", "next_check": "n"}))
                row = {"plan": {"action": action}, "evaluation": {"passed": False, "objective": 1.0}}
                state = {"status": "exploring", "rounds": [row]}
                self.assertFalse(advise(state, "mock", course_pdca.CONTRACT, response))
                state["rounds"].append(row)
                self.assertTrue(advise(state, "mock", course_pdca.CONTRACT, response))
                self.assertFalse(advise(state, "mock", course_pdca.CONTRACT, response))
                self.assertEqual(response.call_args.kwargs["model"], "gpt-6.2-astra")
                self.assertEqual(state["diagnostics"][0]["trigger"], trigger)
                response.assert_called_once()

    def test_modern_cycle_records_fixed_holdout_and_sol_menu(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            now = datetime.now(timezone.utc)
            versions = {"model_ver": "nominal", "fw_ver": None, "ctrl_ver": "reference"}
            design = {**versions, "rpm": 120, "seed": 42, "sha256": {}, "reference_gains": [25, 25]}
            snapshot = {"status": "completed", "course_comparison": {}}
            save(root / "course-plan.json", design)
            save(root / "summary.json", snapshot)
            save(root / "run-manifest.json", {**design, "search_engine": "optuna", "started_at": now.isoformat(),
                 "deadline": (now + timedelta(hours=2)).isoformat(), "contract": course_pdca.CONTRACT,
                 "scenarios": runner.build_scenarios({}, 42)})

            def measure(context, path, plan, *, fixed_holdout=False):
                path.mkdir(exist_ok=True)
                result = course_result(plan)
                direction = plan["parameters"]["direction"]
                result.update(rpm=120, course_comparison={
                    arm: {direction: {"failures": 0, "mean": dict.fromkeys(runner.METRICS, .01)}}
                    for arm in ("fixed_course", "cross_track", "probe")
                })
                if fixed_holdout:
                    sign = "+1" if direction == "forward" else "-1"
                    original = {"failed": False, "peak_lateral_m": .02}
                    candidate = {"failed": False, "peak_lateral_m": .01}
                    pair = {**result["paired_changes"][f"cross_track/probe/{sign}"],
                            "mean_delta": {"peak_lateral_m": -.01}}
                    result.update(versions, ctrl_ver="candidate", phase="fixed_holdout",
                                  paired_changes={f"initial/probe/{sign}": pair},
                                  paired_conditions=[{"measurements": {"initial": original, "probe": candidate}}] * 12,
                                  course_comparison={arm: {direction: {"failures": 0, "mean": value}}
                                                     for arm, value in (("initial", original), ("probe", candidate))})
                save(path / "summary.json", result)

            task = replace(course_pdca.COURSE_TASK, runner=measure)
            with (patch.object(course_pdca, "COURSE_TASK", task),
                  patch.object(course_pdca, "execute", side_effect=measure) as holdout,
                  patch.object(course_pdca, "ask", return_value='{"purpose":"昼の評価","steps":["比較"],"stop_conditions":["停止"]}') as ask):
                self.assertEqual(course_pdca.run_cycle(root, snapshot, None, None)["status"], "exploring")
                state = course_pdca.run_cycle(root, snapshot, "mock", None)
            self.assertEqual(state["status"], "validated")
            self.assertEqual(state["day_validation_menu"]["model"], "gpt-6.2-sol")
            self.assertEqual(ask.call_args.kwargs["model"], "gpt-6.2-sol")
            self.assertTrue(holdout.call_args.kwargs["fixed_holdout"])
            trend = json.loads((root / "summary.json").read_text())["drift"]
            self.assertEqual(trend["points"][0]["initial_gain_deg_per_m"], 25)
            self.assertAlmostEqual(trend["points"][0]["mean_delta_m"], -.01)
            from night_report import generate

            with patch.dict("os.environ", {"OPENAI_API_KEY": ""}):
                destination = root / "review"
                generate(root, destination, cutoff=True)
            self.assertEqual(json.loads((destination / "drift.json").read_text()), trend)
            self.assertIn("翌昼の実機検証メニュー", (destination / "evidence.md").read_text())


if __name__ == "__main__":
    unittest.main()
