import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from motion_setup import _probe, discover


BODY = {"configuration": "上半身なし", "drive_tag": "73B11C18"}
SITE_RECORD = {"run": "20261203-001800-grounded-1TJ4tA", "data": BODY}
STORED = {
    "host": "simsync-minipc", "repo": "/home/robot/Desktop/Differential-Swerve-Drive",
    "body": "以前の構成", "drive_tag": "aaaaaaaa", "wall_m": 1.4, "normal_deg": -88.5,
    "launcher_drive_tag": "73b11c18", "launcher_sha256": "b" * 64,
}


class MotionSetupTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = Path(temporary.name)
        self.settings = self.store / "motion-session.json"
        (self.store / "straight-ssh.json").write_text('{"host":"mini-pc-test"}')

    def test_remote_candidate_does_not_infer_wall(self):
        observed = {"repo": STORED["repo"], "last": SITE_RECORD, "launcher_sha256": "c" * 64}
        with patch("motion_setup._probe", return_value=(observed, "")) as probe:
            data = discover(self.store, self.store)
        probe.assert_called_once_with("mini-pc-test", "", local_proof_required=False)
        self.assertEqual(data["config"]["repo"], STORED["repo"])
        self.assertEqual(data["config"]["drive_tag"], "73b11c18")
        self.assertNotIn("wall_m", data["config"])
        self.assertNotIn("launcher_sha256", data["config"])
        self.assertIn("最終記録", data["recorded"])
        self.assertFalse(self.settings.exists())

    def test_same_reviewed_site_preserves_distance_settings(self):
        self.settings.write_text(json.dumps(STORED))
        observed = {"repo": STORED["repo"], "last": SITE_RECORD, "launcher_sha256": "b" * 64}
        with patch("motion_setup._probe", return_value=(observed, "")):
            data = discover(self.store, self.store)
        self.assertEqual(data["config"]["launcher_sha256"], STORED["launcher_sha256"])
        self.assertEqual(data["config"]["normal_deg"], STORED["normal_deg"])
        self.assertEqual(data["config"]["drive_tag"], "73b11c18")
        self.assertEqual(json.loads(self.settings.read_text()), STORED)

    def test_site_reviewed_distance_can_be_discovered_without_local_settings(self):
        reviewed = {key: STORED[key] for key in ("wall_m", "normal_deg", "launcher_drive_tag", "launcher_sha256")}
        observed = {"repo": STORED["repo"], "last": SITE_RECORD, "launcher_sha256": "b" * 64,
                    "reviewed_distance": reviewed}
        with patch("motion_setup._probe", return_value=(observed, "")):
            data = discover(self.store, self.store)
        self.assertEqual(data["config"]["wall_m"], STORED["wall_m"])
        self.assertFalse(self.settings.exists())

    def test_unreachable_archived_draft_requires_existing_path(self):
        archive = {**SITE_RECORD, "source": "archive"}
        with patch("motion_setup._probe", return_value=({}, "hostname")), \
                patch("motion_setup._archive_config", return_value=archive):
            data = discover(self.store, self.store)
        self.assertIsNone(data["config"])
        self.assertEqual(data["draft"], dict(host="mini-pc-test", body="上半身なし", drive_tag="73b11c18"))
        self.assertIn("アーカイブ", data["recorded"])
        self.assertIn("解決", data["message"])
        self.assertFalse(self.settings.exists())

    def test_default_local_detection_requires_existing_run_evidence(self):
        observed = {"repo": STORED["repo"], "last": SITE_RECORD, "launcher_sha256": None}
        with patch("motion_setup._probe", side_effect=[({}, "hostname"), (observed, "")]) as probe:
            data = discover(self.store, self.store)
        self.assertEqual(data["config"]["host"], "")
        probe.assert_called_with("", "", local_proof_required=True)

    def test_probe_uses_bounded_strict_hostkey_ssh(self):
        result = subprocess.CompletedProcess([], returncode=255, stdout="",
                                             stderr="ssh: Could not resolve hostname mini-pc-test")
        with patch("motion_setup.subprocess.run", return_value=result) as run:
            self.assertEqual(_probe("mini-pc-test", "", local_proof_required=False), ({}, "hostname"))
        command = run.call_args.args[0]
        self.assertIn("-oStrictHostKeyChecking=yes", command)
        self.assertIn("-oUpdateHostKeys=no", command)
        self.assertGreater(run.call_args.kwargs["timeout"], 0)
        self.assertIn("python3 -I -c", command[-1])


if __name__ == "__main__":
    unittest.main()
