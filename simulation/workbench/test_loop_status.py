from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from loop_status import LoopStore, trace_xy, verdict
from task_registry import get_task


class LoopStatusTest(unittest.TestCase):
    def test_trace_preserves_gaps_and_only_marks_run_end(self):
        value = trace_xy({"simulation": {"trajectory": [[0, 1, 2, 3], [0, None, 0, 0]]},
                          "identification": {"trajectories": [{"segments": [
                              [[0, 1, 2, 3]], [[4, 5, 6, 7]]]}]}})
        self.assertEqual(value["sim"][0]["points"], [[1, 2, 3]])
        self.assertEqual([segment["terminal"] for segment in value["real"]], [False, True])
    def test_robust_curve_plan_and_result(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            loop = LoopStore(root / "store", root)
            plan = dict(task_id="curve_tracking", search_engine="robust", fw_ver="cbc11e52")
            loop.save_plan(plan)
            folder = root/"tmp/straight-f405-lab-20261215-night"
            folder.mkdir(parents=True)
            (folder/"run-manifest.json").write_text(json.dumps(plan))
            (folder/"field-diagnostic.json").write_text('[{"api":"ok"}]')
            status = loop.overview(get_task("curve_tracking"))
            self.assertIn("2 m/s",status["verdict"]["subline"])
            self.assertEqual(status["nights"][0]["diagnostic_api"],"ok")
            self.assertFalse(status["field_alignment"])

    def test_alignment_is_shown_on_the_reserved_night_only(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            now = datetime.fromisoformat("2026-12-13T21:00:00+09:00")
            store = LoopStore(root/"store", root, now)
            store.save_plan(dict(task_id="curve_tracking", search_engine="fixed",
                                 field_alignment_on="2026-12-14"))
            task = get_task("curve_tracking")
            self.assertTrue(store.overview(task)["field_alignment"])
            folder = root/"tmp/straight-f405-lab-20261214-night"
            folder.mkdir(parents=True)
            (folder/"run-manifest.json").write_text('{"task_id":"field_alignment"}')
            (folder/"field-diagnostic.json").write_text('[{"api":"ok"}]')
            store.now = datetime.fromisoformat("2026-12-14T01:15:00+09:00")
            info = store.overview(task)
            self.assertFalse(info["field_alignment"])
            self.assertEqual(info["nights"][0]["diagnostic_api"], "ok")

    def test_curve_review_is_not_inferred_from_pdca(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            loop = LoopStore(root / "store",root)
            folder = root/"tmp/straight-f405-lab-20261212-night"
            folder.mkdir(parents=True)
            plan = dict(task_id="curve_tracking",search_engine="fixed")
            loop.save_plan(plan)
            (folder/"run-manifest.json").write_text(json.dumps(plan))
            (folder/"monitor.jsonl").write_text('{"api":"missing_key"}\n{"api":"ok"}\n{"api":')
            state = loop.overview(get_task("curve_tracking"))
            self.assertEqual(state["plan"]["search_engine"],"fixed")
            self.assertEqual(state["nights"][0]["reviews"],dict(ok=1,total=2,latest="ok"))
            (folder / "fixed-diagnostic.json").write_text('{"api":"http_429"}')
            (folder / "monitor.jsonl").write_text('{"api":"ValueError","api_incomplete_reason":"max_output_tokens"}\n')
            updated = loop.overview(get_task("curve_tracking"))["nights"][0]
            self.assertEqual(updated["diagnostic_api"], "http_429")
            self.assertEqual(updated["reviews"]["latest"], "max_output_tokens")

    def test_priority(self):
        remaining = dict.fromkeys(("stuck", "refit", "field_pending", "ready", "good"), True)
        for flag, status in zip(tuple(remaining), ("stuck", "refit", "field", "ready", "good")):
            self.assertEqual(verdict(remaining)["status"], status)
            del remaining[flag]
        self.assertEqual(verdict(remaining)["status"], "idle")

    def test_nights_and_saved_diagnostic(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            loop = LoopStore(root / "store", root, datetime.fromisoformat("2026-12-09T12:00:00+09:00"))
            task = get_task("straight_course")
            def night(date, files):
                directory = root / "tmp" / f"straight-f405-lab-{date}-night"
                directory.mkdir(parents=True)
                for name, content in files.items():
                    (directory / (name+".json")).write_text(json.dumps(content))
            night("20261207", {"summary": {"status": "done"}, "pdca": {"status": "failed"}})
            manifest = {"task_id": task.id}
            night("20261208", {"run-manifest": manifest, "summary": {"status": "completed"}})
            self.assertEqual([row["legacy"] for row in loop.nights(task)], [False, True])
            self.assertEqual(loop.overview(task)["verdict"]["status"], "refit")
            night("20261209", {"run-manifest": manifest, "pdca": {"status": "exploring",
                  "diagnostics": [{"trigger": "plateau"}]}})
            self.assertEqual(loop.overview(task)["verdict"]["status"], "stuck")
            self.assertEqual(loop.nights(get_task("spin")), [])

    def test_field_localization_requires_a_saved_reference(self):
        from loop_field import evaluate_straight
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            series_id = "a"*32
            job = root/"motion"/f"{series_id}-1"
            job.mkdir(parents=True)
            (job/"session-state.json").write_text(json.dumps({"id":job.name,"series_id":series_id,
                "result":{"outcome":"completed"}}))
            path = job/"evaluation.json"
            limits = get_task("straight_course").refit_threshold
            evidence = {"position_rmse_mm": 4., "yaw_rmse_deg": .25}
            path.write_text(json.dumps({"field_localization":evidence}))
            with self.assertRaisesRegex(ValueError,"recorded trajectory reference"):
                evaluate_straight({"id":series_id},root/"motion",limits)
            evidence["reference"] = "recorded-reference"
            path.write_text(json.dumps({"field_localization":evidence}))
            self.assertEqual(evaluate_straight({"id":series_id},root/"motion",limits)["result"],"pass")
