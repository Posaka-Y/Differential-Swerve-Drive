import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from motion_nightly import queue, read, run_one


class NightlyTests(unittest.TestCase):
    def test_one_pair_keeps_trial_and_compares_candidate_against_real_mean(self):
        with tempfile.TemporaryDirectory() as store:
            directory = Path(store) / "motion-series" / "sample"
            directory.mkdir(parents=True)
            condition = {"mode": "distance", "motion": "translate", "direction": "forward", "rpm": 120, "distance_m": 3}
            metrics = {"final_x_mm": 1, "final_y_mm": -7, "final_yaw_deg": .1}
            series = dict(complete=True, condition=condition, body="上半身なし",
                          analysis={"metrics": {key: {"n": 3, "mean": value} for key, value in metrics.items()}})
            with self.assertRaises(ValueError):
                queue(directory, series, "任意コマンド")
            queue(directory, series, "heading_less")
            other = directory.with_name("older")
            other.mkdir()
            queue(other, series, "heading_more")
            self.assertEqual(read(directory)["phase"], "queued")
            with self.assertRaises(ValueError):
                queue(directory, series, "heading_less")
            baseline = dict(outcome="completed", metrics=dict(metrics, final_y_mm=8), physics={"usd_sha256": "a"})
            changed = dict(baseline, metrics=dict(metrics, final_y_mm=-6))
            with (patch("motion_nightly.predict", side_effect=[baseline, changed]) as predict,
                  patch("motion_nightly.resources_available", return_value=True)):
                run_one(store, series_id=directory.name)
                run_one(store, series_id=directory.name)
            self.assertEqual(read(other)["phase"], "queued")
            self.assertEqual(predict.call_count, 2)
            self.assertEqual(predict.call_args_list[0].args[0], predict.call_args_list[1].args[0])
            self.assertEqual(predict.call_args.kwargs, {"variation": "heading_less"})
            result = json.loads((directory / "nightly.json").read_text())
            self.assertEqual(result["baseline"]["errors"]["final_y_mm"], 15)
            self.assertEqual(result["candidate"]["errors"]["final_y_mm"], 1)
