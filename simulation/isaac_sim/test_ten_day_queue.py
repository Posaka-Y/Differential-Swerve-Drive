"""Unit tests for the 10-day autonomous simulation queue runner."""

from datetime import datetime
from pathlib import Path
import tempfile
import unittest

from simulation.isaac_sim import ten_day_queue as q


class TenDayQueueTest(unittest.TestCase):
    def test_window_slots(self):
        self.assertEqual(q.current_slot(datetime(2026, 12, 26, 0, 10, tzinfo=q.TOKYO)), "night")
        self.assertEqual(q.current_slot(datetime(2026, 12, 26, 5, 54, tzinfo=q.TOKYO)), "night")
        self.assertEqual(q.current_slot(datetime(2026, 12, 26, 6, 0, tzinfo=q.TOKYO)), "day")
        self.assertEqual(q.current_slot(datetime(2026, 12, 26, 23, 44, tzinfo=q.TOKYO)), "day")
        self.assertEqual(q.current_slot(datetime(2026, 12, 26, 23, 50, tzinfo=q.TOKYO)), "buffer")

    def test_job_catalog_unique_and_valid_deps(self):
        jobs = q.build_default_jobs(Path("/tmp/test-ten-day"))
        ids = [j.job_id for j in jobs]
        self.assertEqual(len(ids), len(set(ids)))
        seen = set()
        for job in jobs:
            for dep in job.depends_on:
                self.assertIn(dep, seen, f"dependency {dep} must appear before {job.job_id}")
            seen.add(job.job_id)

    def test_selection_respects_slot_and_dependencies(self):
        jobs = [
            q.SimJob("d1", 1, "day", "main", "Day 1", ["true"], 60, "/tmp/d1"),
            q.SimJob("n1", 1, "night", "main", "Night 1", ["true"], 60, "/tmp/n1"),
            q.SimJob("d2", 2, "day", "sub", "Day 2", ["true"], 60, "/tmp/d2", depends_on=("d1",)),
        ]
        state = {"jobs": {}}
        day_now = datetime(2026, 12, 26, 12, 0, tzinfo=q.TOKYO)
        night_now = datetime(2026, 12, 26, 1, 0, tzinfo=q.TOKYO)

        self.assertEqual(q.select_next_job(jobs, state, allowed_slot="any", ignore_window=False, now=day_now).job_id, "d1")
        self.assertEqual(q.select_next_job(jobs, state, allowed_slot="any", ignore_window=False, now=night_now).job_id, "n1")

        # Fail d1 -> d2 becomes skipped_dep
        state["jobs"]["d1"] = {"status": "failed"}
        self.assertTrue(q.mark_blocked_jobs(jobs, state))
        self.assertEqual(state["jobs"]["d2"]["status"], "skipped_dep")
        self.assertIsNone(q.select_next_job(jobs, state, allowed_slot="any", ignore_window=False, now=day_now))

    def test_at_most_one_night_job_per_calendar_date(self):
        jobs = [
            q.SimJob("n1", 1, "night", "main", "Night 1", ["true"], 60, "/tmp/n1"),
            q.SimJob("n2", 2, "night", "main", "Night 2", ["true"], 60, "/tmp/n2"),
        ]
        night_now = datetime(2026, 12, 26, 2, 0, tzinfo=q.TOKYO)
        state = {"jobs": {"n1": {"status": "failed", "started_at": "2026-12-26T00:01:00+09:00"}}}
        self.assertIsNone(q.select_next_job(jobs, state, allowed_slot="any", ignore_window=False, now=night_now))
        next_night = datetime(2026, 12, 27, 0, 5, tzinfo=q.TOKYO)
        self.assertEqual(q.select_next_job(jobs, state, allowed_slot="any", ignore_window=False, now=next_night).job_id, "n2")

    def test_summary_generation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "run"
            rev = Path(td) / "review"
            jobs = q.build_default_jobs(root)
            state = {"jobs": {jobs[0].job_id: {"status": "done", "duration_s": 42.0}}}
            path = q.write_summary(jobs, state, root, rev)
            text = path.read_text(encoding="utf-8")
            self.assertIn("1 / ", text)
            self.assertIn(jobs[0].job_id, text)


if __name__ == "__main__":
    unittest.main()
