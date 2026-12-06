import fcntl
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from distance_session import run_distance, validate_distance
from ground_session import IDLE_LINE


TAG = "73b11c18"
MOTION = dict(motion="translate", direction="forward", mode="distance",
              rpm=20, distance_m=0.35)


class DistanceSessionTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "現地 checkout"
        self.base = self.repo / ".local/simsync"
        self.base.mkdir(parents=True)
        self.venv = self.repo / ".venv/bin"
        self.venv.mkdir(parents=True)
        self.readback = self.venv / "python"
        self.readback.write_text(f"#!/bin/sh\necho '{IDLE_LINE}'\n")
        self.readback.chmod(0o700)
        self.launcher = self.base / "run.sh"
        self.request = dict(MOTION, host="", repo=str(self.repo), run_dir=str(self.root / "artifacts"),
                            wall_m=1.424, normal_deg=-88.5, body="台車", drive_tag=TAG,
                            launcher_drive_tag=TAG)

    def fixture(self, *, reason="automatic plan completed", actual=0.35, tag=TAG):
        script = f"""#!/usr/bin/env python3
import json
from pathlib import Path
import sys

name, plan_path, wall, normal = sys.argv[1:]
assert float(wall) == 1.424 and float(normal) == -88.5
plan = json.loads(Path(plan_path).read_text())
output = Path(".local/simsync") / ("20261201-234751_" + name)
output.mkdir()
(output / "plan.json").write_text(json.dumps(plan))
records = []

def record(kind, t, **fields):
    records.append(dict(event=kind, t=t, **fields))

record("auto_plan", 0, drive_tag={tag!r}, plan=plan)
record("auto_origin", 0.1, x_m=0, y_m=0, yaw_deg=0)
record("auto_trial_start", 0.1, trial=0, trial_name="simsync-distance",
       wheel_rpm=20, planned_leg_m=0.35, leg_m={actual!r})
record("auto_phase", 0.2, phase="out")
record("auto_leg_end", 1, leg="out")
record("auto_phase", 1, phase="dwell_out")
record("auto_phase", 2, phase="back")
record("auto_leg_end", 3, leg="back")
record("auto_phase", 3, phase="dwell_back")
record("auto_done", 4, trials=1)
if {reason!r}:
    record("straight_end", 4, reason={reason!r})
for timestamp in (0.1, 3.6, 3.8, 3.99):
    records.append(dict(odom_rec=dict(id="0x304", received_monotonic_s=timestamp,
                                     boot=1, frame_epoch=3, config_revision=2,
                                     value=dict(x_mm=8, y_mm=-2, yaw_deg=1, validity=7))))
(output / "roundtrip.jsonl").write_text("".join(json.dumps(record) + "\\n" for record in records))
(output / "lidar.jsonl").write_text("")
"""
        self.launcher.write_text(script)
        self.launcher.chmod(0o700)
        self.request["launcher_sha256"] = hashlib.sha256(script.encode()).hexdigest()

    def run_fixture(self):
        return run_distance(self.request, lambda _line: None)

    def test_operator_inputs(self):
        self.assertEqual(validate_distance(MOTION), MOTION)
        self.assertEqual(validate_distance(dict(MOTION, rpm=200, distance_m=2))["rpm"], 200)
        for field, value in (("rpm", True), ("rpm", 201), ("distance_m", 0.29),
                             ("distance_m", float("nan")), ("direction", "left")):
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValueError):
                    validate_distance(dict(MOTION, **{field: value}))

    def test_local_round_trip_and_shared_evaluation(self):
        self.fixture()
        result = self.run_fixture()
        self.assertEqual(result["outcome"], "completed", result)
        self.assertTrue(result["idle_verified"])
        self.assertAlmostEqual(result["metrics"]["final_x_mm"], 8)
        self.assertAlmostEqual(result["metrics"]["final_y_mm"], -2)
        self.assertAlmostEqual(result["metrics"]["final_yaw_deg"], 1)
        self.assertEqual(json.loads(Path(result["paths"]["session.json"]).read_text())["drive_tag"], TAG)
        self.assertEqual(json.loads(Path(result["paths"]["plan.json"]).read_text())["trials"][0]["leg_m"], 0.35)
        self.assertIn("lidar.jsonl", result["paths"])

    def test_guard_stop(self):
        self.fixture(reason="yaw deviation -5.05 deg")
        result = self.run_fixture()
        self.assertEqual(result["outcome"], "stopped")
        self.assertEqual(result["stop_reason"], "yaw deviation -5.05 deg")

    def test_shortened_roundtrip(self):
        self.fixture(actual=0.33)
        result = self.run_fixture()
        self.assertEqual(result["outcome"], "stopped")
        self.assertEqual(result["executed_distance_m"], 0.33)

    def test_missing_readback_cannot_complete(self):
        self.fixture()
        self.readback.unlink()
        result = self.run_fixture()
        self.assertEqual(result["outcome"], "unknown")
        self.assertFalse(result["idle_verified"])

    def test_missing_end_cannot_complete(self):
        self.fixture(reason=None)
        self.assertEqual(self.run_fixture()["outcome"], "unknown")

    def test_unreviewed_launcher_refused_before_start(self):
        self.fixture()
        self.request["launcher_sha256"] = "0" * 64
        self.assertEqual(self.run_fixture()["outcome"], "failed")
        self.assertFalse((self.base / "plans").exists())

    def test_legacy_launcher_tag_refused_before_start(self):
        self.fixture()
        self.request["launcher_drive_tag"] = "dffe3202"
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.run_fixture()
        self.assertFalse((self.base / "plans").exists())

    def test_actual_launcher_tag_mismatch_fails(self):
        self.fixture(tag="dffe3202")
        self.assertEqual(self.run_fixture()["outcome"], "failed")

    def test_shared_remote_flock_refuses_parallel_run(self):
        self.fixture()
        with (self.base / "hardware.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.run_fixture()
        self.assertEqual(result["outcome"], "failed")
        self.assertIn("active", result["stop_reason"])
        self.assertFalse((self.base / "plans").exists())

    def test_ssh_transport_disconnect_unknown(self):
        self.fixture()
        self.request["host"] = "sim-test"
        with patch("ground_session.command", return_value=["bash", "-c", "exit 255"]) as command:
            self.assertEqual(self.run_fixture()["outcome"], "unknown")
        self.assertEqual(command.call_args.args[0], "sim-test")
        self.assertFalse((self.base / "plans").exists())


if __name__ == "__main__":
    unittest.main()
