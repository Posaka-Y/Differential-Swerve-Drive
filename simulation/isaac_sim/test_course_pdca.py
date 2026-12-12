from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import course_pdca
from night_resources import save
from night_pdca import TaskSpec, advance
import overnight_review
from simulation_process import run_simulation


def course_result(plan, *, worst_stop=0.002):
    pair = {"valid_pairs": 12, "total_pairs": 12,
            "mean_delta": {"peak_lateral_m": -0.004, "cross_track_rms_m": -0.002},
            "worst_delta": {"peak_lateral_m": 0.003, "stop_error_m": worst_stop, "stop_time_s": 0.02,
                            "peak_yaw_deg": 0.2, "peak_wheel_rpm": 2}}
    direction = "-1" if plan["choice"].startswith("reverse/") else "+1"
    return {"status": "completed", "completed_runs": 36,
            "probe": plan["choice"], "validation": plan["action"] == "validate",
            "reference_gains": [25, 25],
            "paired_changes": {f"{reference}/probe/{direction}": pair
                               for reference in ("fixed_course", "cross_track")}}


class CoursePDCATest(unittest.TestCase):
    def test_review_resumes_plan_and_validates_before_next_night_carryover(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "straight-f405-lab-20261208-night"
            root.mkdir()
            model = root / "model.usda"
            model.write_text("test input")
            save(root / "course-plan.json", {"rpm": 120, "seed": 42, "reference_gains": [25, 25],
                                             "sha256": {str(model): sha256(model.read_bytes()).hexdigest()}})
            save(root / "summary.json", {"status": "completed", "completed_runs": 72, "course_comparison": {}})
            seeds = []
            last_reviews = []
            planned = []

            def propose(key, instructions, evidence, schema):
                actions = schema["properties"]["decision"]["enum"]
                decision = "explore:reverse/15" if not planned else "validate:reverse/15"
                self.assertIn(decision, actions)
                if planned:
                    self.assertTrue(evidence["rounds"][-1]["evaluation"]["passed"])
                planned.append(decision)
                return json.dumps({"decision": decision, "hypothesis": "横ずれが減る",
                                   "prediction": "ピーク横ずれが減る"})

            def measure(command, **kwargs):
                self.assertNotIn("OPENAI_API_KEY", kwargs["env"])
                path = Path(command[2])
                plan = json.loads((path / "plan.json").read_text())
                seeds.append(int(command[command.index("--seed") + 1]))
                if len(seeds) == 1:
                    raise subprocess.TimeoutExpired(command, 1)
                self.assertEqual("--validation" in command, plan["action"] == "validate")
                save(path / "summary.json", course_result(plan))

            def summarize(key, instructions, evidence):
                last_reviews.append(evidence["pdca"].get("status"))
                return "測定と判定を確認"

            now = datetime.now().astimezone()
            next_night = root.with_name("straight-f405-lab-20261209-night")
            with (patch.dict(os.environ, {"OPENAI_API_KEY": "mock", "DSD_LAB_PYTHON": "/unused"}),
                  patch.object(course_pdca, "ask", side_effect=propose),
                  patch.object(overnight_review, "ask", side_effect=summarize),
                  patch.object(course_pdca, "run_simulation", side_effect=measure)):
                overnight_review.review(root, now + timedelta(minutes=1))
                self.assertEqual(planned, [])
                for _ in range(2):
                    overnight_review.review(root, now + timedelta(hours=2))
                self.assertEqual(course_pdca.reference_gains(next_night), (25, 25))
                for _ in range(2):
                    overnight_review.review(root, now + timedelta(hours=2))
            self.assertEqual(planned, ["explore:reverse/15", "validate:reverse/15"])
            self.assertEqual(seeds, [42, 42, 1000042])
            self.assertEqual(last_reviews[-2:], ["exploring", "validated"])
            self.assertEqual(course_pdca.reference_gains(next_night), (25, 15))
            self.assertEqual(course_pdca.reference_gains(next_night, model_ver="different"), (25, 25))
            contract = root / "pdca-contract.json"
            save(contract, {"paired_cases": 7})
            self.assertEqual(course_pdca.reference_gains(next_night), (25, 25))
            save(contract, course_pdca.CONTRACT)
            model.write_text("changed test input")
            self.assertEqual(course_pdca.reference_gains(next_night), (25, 25))

    def test_review_stops_after_two_execution_failures_and_records_detail(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            save(path / "summary.json", {"status": "completed", "course_comparison": {}})
            deadline = datetime.now().astimezone() + timedelta(hours=2)
            with (patch.dict(os.environ, {"OPENAI_API_KEY": "test-secret"}),
                  patch.object(overnight_review, "run_cycle",
                               side_effect=ValueError("changed model; key=test-secret")) as execute,
                  patch.object(overnight_review, "ask", return_value="recorded")):
                for _ in range(4):
                    overnight_review.review(path, deadline)
            self.assertEqual(execute.call_count, 2)
            state = json.loads((path / "pdca.json").read_text())
            self.assertEqual(state["status"], "failed")
            self.assertEqual(state["attempts"], 2)
            self.assertEqual(state["errors"][-1]["message"], "changed model; key=[redacted]")

    def test_zero_gain_does_not_use_self_comparison_noise_to_reject(self):
        plan = {"choice": "reverse/0", "action": "validate"}
        result = course_result(plan)
        pair = result["paired_changes"]["fixed_course/probe/-1"].copy()
        pair["mean_delta"] = {"peak_lateral_m": 0.00001, "cross_track_rms_m": 0.00001}
        result["paired_changes"]["fixed_course/probe/-1"] = pair
        evaluation = course_pdca.evaluate(plan, result)
        self.assertTrue(evaluation["passed"])
        self.assertEqual(evaluation["next_reference_gains"], [25, 0])
        pair["valid_pairs"] = 11
        self.assertFalse(course_pdca.evaluate(plan, result)["passed"])

    def test_inner_and_outer_timeouts_stop_a_grandchild(self):
        with TemporaryDirectory() as temp:
            for inner_timeout in (False, True):
                with self.subTest(inner_timeout=inner_timeout):
                    pid_file = Path(temp) / f"pid-{inner_timeout}"
                    command = [sys.executable, "-c",
                               "import subprocess, sys, time; from pathlib import Path; "
                               "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
                               "Path(sys.argv[1]).write_text(str(child.pid)); time.sleep(30)", str(pid_file)]
                    if inner_timeout:
                        command = [sys.executable, "-c",
                                   "import subprocess, sys; from simulation_process import run_simulation\n"
                                   "try: run_simulation(sys.argv[1:], timeout=1, managed_group=True)\n"
                                   "except subprocess.TimeoutExpired: sys.exit(5)", *command]
                        with self.assertRaises(subprocess.CalledProcessError) as raised:
                            run_simulation(command, timeout=5)
                        self.assertEqual(raised.exception.returncode, 5)
                    else:
                        with self.assertRaises(subprocess.TimeoutExpired):
                            run_simulation(command, timeout=1)
                    stat = Path("/proc") / pid_file.read_text() / "stat"
                    for _ in range(100):
                        try:
                            descendant_state = stat.read_text().rsplit(")", 1)[1].strip().split()[0]
                        except (FileNotFoundError, ProcessLookupError):
                            descendant_state = "exited"
                        if descendant_state in {"Z", "exited"}:
                            break
                        time.sleep(0.01)
                    self.assertIn(descendant_state, {"Z", "exited"})

    def test_stop_error_prevents_carryover_even_if_lateral_error_improves(self):
        plan = {"choice": "reverse/15", "action": "validate"}
        evaluation = course_pdca.evaluate(plan, course_result(plan, worst_stop=0.012))
        self.assertFalse(evaluation["passed"])
        self.assertIn("cross_track: worst_stop_error_m", evaluation["reasons"])

    def test_failed_independent_validation_ends_cycle_without_updating_reference(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            plans = iter(("explore", "validate"))

            def propose(context, actions, rounds):
                action = next(plans)
                self.assertIn(f"{action}:forward/15", actions)
                return {"action": action, "choice": "forward/15",
                        "hypothesis": "横ずれを抑える", "prediction": "停止誤差を維持する"}

            def execute(context, round_path, plan):
                penalty = 0.012 if plan["action"] == "validate" else 0.002
                save(round_path / "summary.json", course_result(plan, worst_stop=penalty))

            for status in ("exploring", "rejected", "rejected"):
                task = TaskSpec("straight_course", course_pdca.PARAMETER_SPACE, course_pdca.build_scenarios,
                                propose, execute, course_pdca.CONTRACT, course_pdca.evaluate)
                candidates = {f"{direction}/15": {"direction": direction, "lateral_gain_deg_per_m": 15}
                              for direction in ("forward", "reverse")}
                result = advance(path, task, candidates, True)
                self.assertEqual(result["status"], status)
            self.assertNotIn("next_reference_gains", result["rounds"][-1]["evaluation"])

    def test_deadline_closes_without_proposing_or_applying_an_exploration(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            save(root / "course-plan.json", {"rpm": 120, "seed": 42, "reference_gains": [25, 25]})
            with patch.object(course_pdca, "ask") as propose:
                state = course_pdca.run_cycle(root, {}, "mock", datetime.now().astimezone() - timedelta(seconds=1))
            self.assertEqual(state, {"status": "deadline_reached", "rounds": []})
            propose.assert_not_called()


if __name__ == "__main__":
    unittest.main()
