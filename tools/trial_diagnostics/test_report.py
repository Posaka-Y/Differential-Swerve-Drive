import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.trial_diagnostics.report import analyze, local_time


class Report(unittest.TestCase):
    def test_clock_wrap(self):
        rows = [{"drive_ms": 5119050, "block_applied16": 2783, "index": 4}]
        self.assertEqual(local_time(rows, 2784, 824082704), (5119050, "STATE"))
        with self.assertRaises(ValueError):
            local_time(rows, 2700, 824082704)
        with self.assertRaises(ValueError):
            local_time(rows, 2784, 824082705)

    def test_short_trace(self):
        rows = [{"drive_ms": 100, "index": 0, "block_applied16": 1}]
        self.assertEqual(local_time(rows, 65537, None), (100, "block_approx"))
        with self.assertRaises(ValueError):
            local_time(rows * 2, 65537, None)

    def test_first_event_survives_missing_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            trial = Path(tmp) / "cross-cycle-20260101-000002"
            trial.mkdir()
            record = json.dumps(
                {
                    "completed": False,
                    "off": False,
                    "first_stop": {"t": 5, "cause": "静止を確認できません"},
                }
            )
            (trial / "result.json").write_text(record)
            (trial / "bag_check.json").write_text("{")
            prior = trial.with_name("cross-cycle-20260101-000001")
            prior.mkdir()
            (prior / "result.json").write_text(record)
            report = analyze(trial)
            self.assertEqual(report["primary"]["code"], "E321")
            self.assertEqual(report["secondary"][0]["code"], "E501")
            self.assertEqual(report["similar"], [prior.name])
            self.assertTrue(report["warnings"])
            self.assertEqual(report["drives"], {})
            prior.with_name(prior.name + ".SEALED.txt").touch()
            self.assertFalse(analyze(trial)["similar"])
            with self.assertRaises(ValueError):
                analyze(prior)
            self.assertEqual((trial / "result.json").read_text(), record)

    @unittest.skipUnless(
        os.getenv("DSD_DIAGNOSTIC_LOGS"), "optional local MCAP integration"
    )
    def test_mcap_decode(self):
        base = Path(os.environ["DSD_DIAGNOSTIC_LOGS"])
        for suffix, motor, kind, prior_drops in [
            ("073715-7a12a8ff", "M1", "isolated_rpm_spike", 2316216),
            ("061605-c79d4f9d", "M2", "rotation_supported", 23156),
            ("065121-f8eeb033", None, None, 962047),
        ]:
            src = base / ("cross-cycle-20261220-" + suffix)
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as tmp:
                trial = Path(tmp) / src.name
                trial.mkdir()
                for file in ("result.json", "bag", "bag_check.json"):
                    (trial / file).symlink_to((src / file).resolve())
                proc = subprocess.run(
                    [sys.executable, "-m", "tools.fullrate.decode", str(trial)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                # Since b297bcf2 the decoder returns 1 for any nonzero TRACE_STATUS
                # drop count, including these DEV9 boot histories. The report must
                # still be produced and must not mask that exit status.
                self.assertEqual(proc.returncode, 1, proc.stderr)
                decoded = json.loads(proc.stdout)
                self.assertEqual(decoded["decoder_errors"], 0)
                for key in ("first_status", "last_status"):
                    self.assertEqual(decoded[key][0][3], prior_drops)
                self.assertEqual(decoded["alignment"]["errors"], 0)
                self.assertEqual(decoded["alignment"]["missing"], 0)
                self.assertEqual([u["continuous"] for u in decoded["units"]], [True]*3)
                out = trial / "diagnostics"
                report = json.loads((out / "report.json").read_text())
                self.assertFalse(report["warnings"])
                self.assertIn("[E321]" if motor else "[OK]", proc.stderr)
                if motor:
                    self.assertIn("motor_2.csv", report["windows"])
                    self.assertEqual(
                        report["drives"]["2"]["motors"][motor]["inference"]["kind"],
                        kind,
                    )
                    self.assertEqual(
                        report["primary"]["evidence"]["violating_units"], [2]
                    )
                else:
                    self.assertFalse(report["windows"])
