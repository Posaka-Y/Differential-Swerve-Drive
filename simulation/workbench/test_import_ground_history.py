import gzip
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from import_ground_history import import_runs
from motion_review import review


RUNS = ("20261203-001441-grounded-1mHGem", "20261203-001642-grounded-GX71fW")


class GroundHistoryTest(unittest.TestCase):
    def setUp(self):
        tempfile_dir = tempfile.TemporaryDirectory()
        self.addCleanup(tempfile_dir.cleanup)
        self.root = Path(tempfile_dir.name)
        self.repo = self.root / "archive"
        self.repo.mkdir()
        self.git("init", "-q")
        self.store = self.root / "store"

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args])

    def snapshot(self, *, valid=True, stopped=False):
        for index, run_id in enumerate(RUNS):
            run = self.repo / "logs/2026-12-02-ground/runs" / run_id
            converted = run / "converted"
            converted.mkdir(parents=True)
            (run / "run_config.json").write_text(json.dumps(dict(drive_tag="73b11c18",
                drive_polarity={"1": -1, "2": 1, "3": 1}, contact="grounded",
                configuration="cart", valid_for_identification=valid)))
            (converted / "manifest.json").write_text(json.dumps(dict(
                alignment=dict(source="site", wheel_sign=[1, -1, 1]), converter_git="c928925")))
            steps = [dict(kind="drive", rpm=100, seconds=1.5), dict(kind="drive", rpm=-100, seconds=1.5)]
            records = [
                dict(event="float_profile", spec="test_mixed_profile.json", steps=steps, wheel_cap_rpm=100, t=0),
                dict(event="float_profile_start", t=1),
                dict(odom_rec=dict(id="0x304", received_monotonic_s=1, boot=1, frame_epoch=1,
                                   config_revision=4, value=dict(x_mm=0, y_mm=0, yaw_deg=0, validity=7))),
                dict(odom_rec=dict(id="0x304", received_monotonic_s=5, boot=1, frame_epoch=1,
                                   config_revision=4, value=dict(x_mm=index, y_mm=2, yaw_deg=3, validity=7))),
            ]
            if not stopped:
                records.append(dict(event="float_profile_done", t=5))
            records.append(dict(event="manual_end", t=5, reason="ODOM lost" if stopped else "float profile completed"))
            (converted / "raw.jsonl.gz").write_bytes(gzip.compress(
                ("\n".join(json.dumps(row) for row in records) + "\n").encode(), mtime=0))
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "Record archived test runs")
        self.git("branch", "other-name")

    def test_preserves_recorded_profiles_and_deduplicates(self):
        self.snapshot()
        first = import_runs(self.repo, "HEAD", RUNS, self.store)
        jobs = [job for job, _ in first]
        self.assertTrue(all(created for _, created in first))
        self.assertTrue(all(job["archived"] for job in jobs))
        self.assertTrue(all(job["result"]["outcome"] == "completed"
                            and job["result"]["idle_verified"] is None for job in jobs))
        self.assertEqual(jobs[0]["request"]["motion"], "archived_profile")
        self.assertNotIn("rpm", jobs[0]["request"])
        self.assertEqual(json.loads(Path(jobs[0]["result"]["paths"]["plan.json"]).read_text())
                         ["steps"][1]["rpm"], -100)
        self.assertEqual(len(list((self.store / "motion").glob("*/session-state.json"))), 2)
        self.assertTrue(all(not created for _, created in import_runs(self.repo, "other-name", RUNS, self.store)))
        group, = review(jobs)["groups"]
        self.assertEqual(group["metrics"]["final_x_mm"]["n"], 2)
        self.assertEqual(group["identity"]["profile_label"], "test_mixed_profile")
        self.assertIsNone(group["identity"]["control"])
        self.assertIsNone(group["identity"]["drive_origin"])
        self.assertIn("acceleration-sweep-100", group["identity"]["archive_cohort"])

    def test_stopped_or_excluded_archives_do_not_contribute(self):
        self.snapshot(valid=False, stopped=True)
        jobs = [job for job, _ in import_runs(self.repo, "HEAD", RUNS, self.store)]
        group, = review(jobs)["groups"]
        self.assertEqual(group["counts"]["stopped"], 2)
        self.assertEqual(group["metrics"]["final_x_mm"]["n"], 0)
        self.assertFalse(jobs[0]["inspection"]["valid_for_repeats"])


if __name__ == "__main__":
    unittest.main()
