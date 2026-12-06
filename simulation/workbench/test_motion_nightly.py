import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from motion_nightly import _compare, queue, read, run_one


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

    def test_steer_offset_candidate_records_out_y_error_only_when_ident_complete(self):
        with tempfile.TemporaryDirectory() as store:
            directory = Path(store) / "motion-series" / "sample"
            directory.mkdir(parents=True)
            condition = {"mode": "distance", "motion": "translate", "direction": "forward", "rpm": 20, "distance_m": 0.35}
            metrics = {"final_x_mm": 1.0, "final_y_mm": 0.8, "final_yaw_deg": 0.0}
            base_series = dict(complete=True, condition=condition, body="上半身なし",
                               analysis={"metrics": {key: {"n": 3, "mean": value} for key, value in metrics.items()}})
            # Not done -> out_y_mm omitted
            queue(directory, {**base_series, "identification": {"phase": "running", "lateral": {"out_endpoint": {"n": 3, "mean_mm": 5.7}}}},
                  "steer_offset_p050")
            self.assertNotIn("out_y_mm", read(directory)["real"])
            # n < 3 -> out_y_mm omitted
            d2 = directory.with_name("partial")
            d2.mkdir()
            queue(d2, {**base_series, "identification": {"phase": "done", "lateral": {"out_endpoint": {"n": 2, "mean_mm": 5.7}}}},
                  "steer_offset_p096")
            self.assertNotIn("out_y_mm", read(d2)["real"])
            # phase == done & n == 3 -> out_y_mm stored and compared
            d3 = directory.with_name("complete")
            d3.mkdir()
            queue(d3, {**base_series, "identification": {"phase": "done", "lateral": {"out_endpoint": {"n": 3, "mean_mm": 5.74}}}},
                  "steer_offset_p096")
            self.assertEqual(read(d3)["real"]["out_y_mm"], 5.74)
            baseline = dict(outcome="completed", metrics=dict(metrics, out_y_mm=0.42), physics={"usd_sha256": "a"})
            changed = dict(baseline, metrics=dict(metrics, out_y_mm=5.83))
            with (patch("motion_nightly.predict", side_effect=[baseline, changed]) as predict,
                  patch("motion_nightly.resources_available", return_value=True)):
                run_one(store, series_id=d3.name)
            self.assertEqual(predict.call_args_list[0].kwargs, {})
            self.assertEqual(predict.call_args_list[1].kwargs, {"variation": "steer_offset_p096"})
            result = read(d3)
            self.assertEqual(result["baseline"]["errors"]["out_y_mm"], 5.32)
            self.assertEqual(result["candidate"]["errors"]["out_y_mm"], 0.09)

    def test_compare_omits_outbound_error_when_only_one_side_has_measurement(self):
        legacy = dict(final_x_mm=1, final_y_mm=.8, final_yaw_deg=0)
        measured = dict(legacy, out_y_mm=0)
        for real, simulated in ((legacy, measured), (measured, legacy)):
            result = dict(outcome="completed", metrics=simulated, physics={})
            self.assertNotIn("out_y_mm", _compare(result, real)["errors"])
