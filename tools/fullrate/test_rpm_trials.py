"""Run integration checks with DSD_TRIAL_SOURCE pointing at the pinned DEV7 host tree."""

import json
import os
import runpy
import tempfile
import unittest
from pathlib import Path

from tools.fullrate.rpm_trials import RPMS, build, profile_source


class Trials(unittest.TestCase):
    def test_bad_speed(self):
        for bad in (0, 14, 61, 15.0, False):
            with self.assertRaises(ValueError):
                profile_source(Path("."), bad)

    def test_reject_changed_source(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "tools").mkdir()
            (root / "tools/dev_drive.py").write_text("unexpected")
            with self.assertRaisesRegex(ValueError, "dev_drive"):
                build(root, root / "plans")
            self.assertFalse((root / "plans").exists())

    @unittest.skipUnless(os.getenv("DSD_TRIAL_SOURCE"), "pinned host tree unavailable")
    def test_four_plans(self):
        with tempfile.TemporaryDirectory() as work:
            dest = Path(work) / "plans"
            root = Path(os.environ["DSD_TRIAL_SOURCE"])
            build(root, dest)
            with self.assertRaises(FileExistsError):
                build(root, dest)
            for rpm in RPMS:
                with self.subTest(rpm=rpm):
                    d = dest / f"rpm{rpm}"
                    p = json.loads((d / "plan.json").read_text())
                    self.assertEqual(p["wheel_rpm_limit"], rpm)
                    self.assertEqual(p["rest_s"], 3)
                    self.assertEqual(p["distance_each_m"], 0.8)
                    self.assertGreater(p["after_500ms_each_end_s"], 2)
                    self.assertAlmostEqual(
                        p["predicted_hz"]["28"], rpm * 19 * 11 * 28 / (32 * 60)
                    )
                    pkg = d / "dsd_ros2"
                    node = (pkg / "roundtrip_node.py").read_text()
                    self.assertIn("self.send(0x19,", node)
                    self.assertIn("self.cycle.leg_stops", node)
                    self.assertIn(
                        'row.get("leg_stops", {})',
                        (pkg / "trial_recorder_node.py").read_text(),
                    )
                    self.assertIn(
                        "from .rpm_profile import SPEED, Plan, TRIAL_RPM", node
                    )
                    self.assertIn("if not r1 or options", node)
                    self.assertIn(
                        "bad full-rate trace request",
                        (pkg / "central_bridge_node.py").read_text(),
                    )
                    plan = runpy.run_path(str(pkg / "rpm_profile.py"))["Plan"]
                    pose = (0,) * 7
                    trial = plan()
                    trial.update(0, pose, (0, 0, 0))
                    with self.assertRaisesRegex(RuntimeError, "制御周期"):
                        trial.update(0.101, pose, (0, 0, 0))
                    trial = plan()
                    trial.phase = "home"
                    trial.arrival = 0
                    with self.assertRaisesRegex(RuntimeError, "静止"):
                        trial.update(3.12, pose, (0, 5.665, 0))
