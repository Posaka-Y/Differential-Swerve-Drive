import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from .evaluate import evaluate
from .test_bagpack import v3_bag


def trial(path, history=0, fault=False, sync=80, error=0.01):
    def status(i):
        return {
            "scenario": "hold",
            "phase": "complete" if i == 239 else "running",
            "safety_fault": fault and i == 101,
            "deviations": 0,
            "dwell": i == 239 or (fault and i < 2),
            "error_m": error,
            "error_rad": 0.01,
            "can_drops": history + int(fault and i >= 100),
            "sync_residual_us": sync,
            "battery_v": 24,
            "bus_off": 0,
            "session": [1, 2],
        }

    v3_bag(path, status=status)


class Evaluation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bag = self.root / "test.mcap"
        self.out = self.root / "eval"

    def cli(self, *args, code=0):
        p = subprocess.run(
            [
                sys.executable,
                "-m",
                "tools.bagpack",
                "eval",
                self.bag,
                "--out",
                self.out,
                *args,
            ],
            capture_output=True,
            check=False,
            text=True,
        )
        self.assertEqual(p.returncode, code, p.stderr)
        self.assertFalse(p.stderr)
        for ext in ("md", "json"):
            self.assertLessEqual((self.out / f"eval_report.{ext}").stat().st_size, 6144)
        return json.loads((self.out / "eval_report.json").read_text())

    def test_pass(self):
        trial(self.bag)
        r = self.cli()
        self.assertEqual(r["verdict"], "PASS")
        self.assertTrue(r["sysid"]["validated_on_holdout"])
        self.assertEqual(r, self.cli("--with-sysid"))
        self.assertFalse(r["windows"])

    def test_fault(self):
        trial(self.bag, fault=True)
        r = self.cli("--no-sysid")
        self.assertEqual(r["verdict"], "FAIL")
        self.assertEqual(r["safety"]["new_drops"]["value"], 1)
        self.assertGreater(r["metrics"]["rerotations"], 0)
        self.cli("--strict-exit", "--no-sysid", code=1)
        self.assertTrue(1 <= len(r["windows"]) <= 3)
        for w in r["windows"]:
            with (self.out / w["file"]).open() as f:
                times = [float(row["t"]) for row in csv.DictReader(f)]
            self.assertIn(w["t"], times)
            self.assertTrue(all(abs(t - w["t"]) <= 0.500001 for t in times))

    def test_history_and_baseline(self):
        trial(self.bag, 106)
        r = self.cli("--strict-exit", "--no-sysid")
        self.assertEqual(r["verdict"], "WARN")
        self.assertEqual(r["safety"]["new_drops"]["value"], 0)
        self.assertFalse(r["windows"])
        trial(self.bag, sync=5, error=0.02)
        diff = self.cli("--baseline", self.out / "eval_report.json", "--no-sysid")[
            "baseline"
        ]
        self.assertEqual(diff["sync_us"]["status"], "IMPROVED")
        self.assertEqual(diff["rms_m"]["status"], "REGRESSED")
        self.assertEqual(diff["fault_count"]["status"], "UNCHANGED")

    def test_wrapper_and_diagnostics(self):
        trial(self.bag)
        (self.root / "result.json").write_text('{"completed":true,"off":true}')
        self.assertEqual(self.cli("--no-sysid")["diagnostics"]["primary"], "OK")
        folder = self.root / "diagnostics"
        folder.mkdir()
        motor = {"inference": {"kind": "isolated_rpm_spike"}}
        (folder / "report.json").write_text(
            json.dumps(
                {
                    "primary": {"code": "E321"},
                    "drives": {"2": {"motors": {"M1": motor}}},
                }
            )
        )
        wrapper = Path(__file__).resolve().parents[1] / "linux/run_trial_eval.sh"
        p = subprocess.run(
            [wrapper, "--eval-only", self.root, "--out-dir", self.root],
            cwd=self.root,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("E321", p.stdout)
        self.assertIn("isolated_rpm_spike", p.stdout)

    def test_launch_hook_offline(self):
        trial(self.bag)
        fake = self.root / "ros2"
        fake.write_text(
            '#!/bin/sh\nset -eu\necho "$@" > "$TRIAL_ARGS"\nmkdir rosbag2_test\ncp "$TRIAL_SAMPLE" rosbag2_test/run.mcap\n'
        )
        fake.chmod(0o755)
        wrapper = Path(__file__).resolve().parents[1] / "linux/run_trial_eval.sh"
        args = self.root / "args"
        env = {
            **os.environ,
            "PATH": str(self.root) + os.pathsep + os.environ["PATH"],
            "TRIAL_SAMPLE": str(self.bag),
            "TRIAL_ARGS": str(args),
        }
        p = subprocess.run(
            [wrapper, "--sim", "--out-dir", "test output"],
            env=env,
            cwd=self.root,
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertIn("mode:=trial", args.read_text())
        self.assertIn("bag_profile:=control", args.read_text())
        self.assertIn("sim:=true", args.read_text())
        self.assertIn("# hold — PASS", p.stdout)

    def test_spec_and_missing_status(self):
        spec = self.root / "trial.yaml"
        spec.write_text("scenario: hold\ntolerance_m: 0.005\n")
        trial(self.bag)
        r = self.cli("--spec", spec, "--no-sysid")
        self.assertEqual(r["quality"]["hold_m"]["status"], "FAIL")
        self.assertEqual(r["safety"]["error_m"]["status"], "PASS")
        spec.write_text("scenario: hold\ncritical_battery_v: 24.1\n")
        r = self.cli("--spec", spec, "--no-sysid")
        self.assertEqual(r["safety"]["critical_power"]["status"], "FAIL")
        v3_bag(self.bag)
        self.assertEqual(self.cli("--no-sysid")["verdict"], "INCOMPLETE")
        self.assertFalse(list((self.out / "windows").glob("*.csv")))

    def test_mcap_and_digest_baselines(self):
        from .digest import write

        a = self.root / "previous.mcap"
        trial(a, sync=1001)
        write(a, self.root)
        self.assertEqual(evaluate(a, self.out, sysid=False)["verdict"], "FAIL")
        trial(self.bag, sync=1000)
        for path in (a, self.root / "digest.json"):
            r = self.cli("--baseline", path, "--no-sysid")
            self.assertEqual(r["baseline"]["sync_us"]["delta"], -1)
            self.assertEqual(r["verdict"], "PASS")

    def test_central(self):
        path = self.root / "data.jsonl"
        for new, boot, off, verdict in [
            (106, 1, 0, "WARN"),
            (107, 1, 0, "FAIL"),
            (107, 2, 0, "WARN"),
            (106, 1, 1, "FAIL"),
        ]:
            rows = [
                {
                    "t": i * 0.1,
                    "topic": "/diagnostics",
                    "data": {
                        "status": [
                            {
                                "name": "Central",
                                "level": 0,
                                "message": "",
                                "values": {
                                    "boot_id": str(b),
                                    "odom_tx_drops": str(v),
                                    "bus_off": str(off),
                                    "sync_us": "120",
                                },
                            }
                        ]
                    },
                }
                for i, (b, v) in enumerate([(1, 106), (boot, new)])
            ]
            rows.append(
                {
                    "t": 0.1,
                    "topic": "/trial/status",
                    "data": {"phase": "complete", "scenario": "hold"},
                }
            )
            path.write_text("".join(json.dumps(r) + "\n" for r in rows))
            r = evaluate(path, self.out)
            self.assertEqual(r["verdict"], verdict)
            self.assertEqual(r["metrics"]["sync_us"], 120)
            self.assertIn("skipped", r["sysid"]["status"])

    def test_final_home_is_independent_of_tracking_and_completion(self):
        from math import radians

        status = dict(scenario="multi", preset="hold", phase="aborted", segment="home",
                      reason="home outside 30 mm / 2 degrees", round_index=5, leg=9,
                      dwell=True, safety_fault=True, error_m=.01675, error_rad=radians(2.28),
                      deviations=0, quality_pass=True)
        path = self.root / "home.jsonl"

        def report(**changes):
            row = dict(t=0, topic="/trial/status", data=status | changes)
            path.write_text(json.dumps(row) + "\n")
            return evaluate(path, self.out, sysid=False)

        r = report()
        self.assertEqual((r["phase"], r["verdict"]), ("aborted", "FAIL"))
        self.assertTrue(r["run_completed"])
        self.assertFalse(r["return_accuracy_passed"])
        self.assertEqual(r["safety"]["safety_fault"]["status"], "FAIL")
        for reason in ("operator stop", "tracking safety limit", "保持期限超過"):
            self.assertFalse(report(reason=reason)["run_completed"])
        early = report(round_index=4, leg=7)
        self.assertFalse(early["run_completed"])
        self.assertIsNone(early["return_accuracy_passed"])
        status.update(phase="complete", safety_fault=False, reason=None)
        self.assertEqual(report()["verdict"], "FAIL")
        self.assertTrue(report(error_m=.03, error_rad=-radians(2))["return_accuracy_passed"])
        self.assertFalse(report(error_m=.0301, error_rad=0.)["return_accuracy_passed"])
        del status["error_rad"]
        self.assertIsNone(report()["return_accuracy_passed"])
