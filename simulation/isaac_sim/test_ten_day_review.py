"""Unit tests for context-aware 10-day API reviewer."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from simulation.isaac_sim import ten_day_review as tr


class TenDayReviewTest(unittest.TestCase):
    def test_select_context_docs_matches_job_domain(self):
        pickup_docs = [name for name, _, _ in tr.select_context_docs("day1_04a_speed_sweep")]
        self.assertIn("supply_pickup_milestones", pickup_docs)
        lab_docs = [name for name, _, _ in tr.select_context_docs("night1_lab_translation_120")]
        self.assertIn("night_sim_workflow", lab_docs)
        self.assertIn("lab_distance_ramp_optuna", lab_docs)
        trench_docs = [name for name, _, _ in tr.select_context_docs("day3_red11_short_physx")]
        self.assertIn("sim_review_index", trench_docs)

    def test_review_job_writes_json_and_md_with_context(self):
        fake_reply = json.dumps({
            "verdict": "pass",
            "summary": "全テスト通過",
            "context_alignment": "計画通り",
            "risks_and_caveats": ["シムのみ"],
            "next_experiments": ["実走確認"],
            "hardware_reopen_checklist": ["実機原点確認"],
            "follow_up_hypothesis": "速度0.2m/sで5mm以内",
        }, ensure_ascii=False)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out = root / "out.json"
            out.write_text('{"ok": true}', encoding="utf-8")
            log = root / "job.log"
            log.write_text("Ran 10 tests\nOK\n", encoding="utf-8")
            env_file = root / "review.env"
            env_file.write_text("OPENAI_API_KEY=test-key\n", encoding="utf-8")
            with patch.object(tr, "ask", return_value=fake_reply) as mocked:
                rec = tr.review_job(
                    job_id="day1_04a_speed_sweep",
                    day=1,
                    slot="day",
                    track="main",
                    title="04a 速度スイープ",
                    job_status="done",
                    duration_s=12.3,
                    output_path=out,
                    log_path=log,
                    review_dir=root / "review",
                    env_file=env_file,
                )
            self.assertEqual(rec["model"], "gpt-6.2-sol")
            self.assertEqual(rec["review"]["verdict"], "pass")
            self.assertIn("supply_pickup_milestones", rec["context_docs"])
            self.assertTrue((root / "review/reviews/day1_04a_speed_sweep.md").exists())
            self.assertEqual(mocked.call_count, 1)


if __name__ == "__main__":
    unittest.main()
