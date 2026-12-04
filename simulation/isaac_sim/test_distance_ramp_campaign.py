"""Check a distance-ramp study without acquiring the shared GPU."""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import optuna

import campaign
from lab_batch import load_cases
from straight_speed_ramp import distance_rpm
from straight_lateral_control import lateral_steer_offset_deg


class DistanceRampCampaignTest(unittest.TestCase):
    def test_launch_and_braking_are_independent(self):
        self.assertEqual(distance_rpm(120, 0.5, 100), 40)
        self.assertEqual(distance_rpm(120, 0.5, 100, accel_rpm_s=50), 25)
        self.assertLess(distance_rpm(120, 10, 0.02, brake_rpm_s=50), distance_rpm(120, 10, 0.02))

    def test_persistent_search_and_paired_holdout(self):
        optuna.logging.set_verbosity(optuna.logging.WARNING)
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            calls = []

            def simulate(folder, label, cases, config, timeout=240):
                plan = folder / "test-plan.json"
                plan.write_text(json.dumps(cases))
                cases = load_cases(plan)
                calls.append((label, cases))
                accel = cases[0]["accel_rpm_s"]
                return [
                    dict(case, score=abs(accel - 50) / 100 + 4, failed=False,
                         stop_time_s=4, stop_error_m=0.004, peak_lateral_m=0.01,
                         peak_yaw_deg=0.5, peak_wheel_rpm=124)
                    for case in cases
                ]

            args = SimpleNamespace(
                directory=directory, calibration=None, usd=directory, library=directory,
                device="cuda:0", duration=12, stop=1, seed=12, envs=6, batch_size=2,
                objective="distance-ramp", cruise_rpm=120, distance_m=3, hours=0.01,
                trials=2, plateau_window=20, plateau_delta=0.003, monitor_every=0, monitor_minutes=0, wait_for_gpu=None,
            )
            with patch.object(campaign, "inputs", return_value={}), patch.object(
                campaign, "run_batch", side_effect=simulate
            ):
                campaign.night(args)
                args.trials = 5
                campaign.night(args)
            packet = json.loads((directory / "day-tests.json").read_text())
            self.assertTrue(packet["simulation_holdout"]["improved"])
            self.assertEqual(packet["baseline"], {"accel_rpm_s": 80, "brake_rpm_s": 80})
            self.assertEqual(packet["candidate"], {"accel_rpm_s": 50, "brake_rpm_s": 80})
            self.assertEqual(len([label for label, _ in calls if label.startswith("trial-")]), 5)
            baseline, candidate = (cases for _, cases in calls[-2:])
            self.assertEqual([case["friction"] for case in baseline], [case["friction"] for case in candidate])
            self.assertNotEqual(baseline[0]["friction"], calls[0][1][0]["friction"])

    def test_progress_and_plateau_reviews_select_different_models(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            reply = json.dumps({"status": "inspect", "summary": "paired", "hypothesis": "test"})
            with patch.dict(campaign.os.environ, OPENAI_API_KEY="test-only"), patch.object(
                campaign, "ask", return_value=reply
            ) as review:
                campaign.monitor(directory, "progress", {"completed": 10})
                campaign.monitor(directory, "plateau", {"completed": 20}, plateau=True)
            self.assertEqual([call.kwargs["model"] for call in review.call_args_list],
                             ["gpt-6.2-sol", "gpt-6.2-astra"])
            self.assertEqual(json.loads((directory / "monitor-plateau.json").read_text())["codex"]["status"],
                             "inspect")

    def test_translation_cases_span_eight_axes_and_holdout_rejects_worse_cross_track(self):
        config = {
            "objective": "translation", "campaign_id": "test", "cruise_rpm": 120,
            "distance_m": 3, "friction_range": (0.35, 0.65), "torque_scale_range": (0.9, 1.1), "envs": 8,
        }
        baseline_gain = {"lateral_gain_deg_per_m": 0}
        candidate_gain = {"lateral_gain_deg_per_m": 25}
        baseline_cases = campaign.ramp_cases(config, 1, baseline_gain)
        candidate_cases = campaign.ramp_cases(config, 1, candidate_gain)
        pairs = list(zip(baseline_cases, candidate_cases))
        self.assertEqual(len({case["travel_angle_deg"] for case in baseline_cases}), 8)
        for before, after in pairs:
            self.assertEqual(dict(before, **candidate_gain), after)
            self.assertEqual(after["accel_rpm_s"], after["brake_rpm_s"])
        self.assertEqual(lateral_steer_offset_deg(0.3, 25), -6)
        self.assertEqual(lateral_steer_offset_deg(-0.1, 25), 2.5)
        trial = SimpleNamespace(number=1, params=candidate_gain)
        baseline = dict(score=5, failed=False, stop_time_s=5, stop_error_m=0, peak_lateral_m=0.02,
                        peak_yaw_deg=0, peak_wheel_rpm=120, cross_track_rms_m=0.01, estimate_peak_error_m=0.005)
        candidate = dict(baseline, score=4, cross_track_rms_m=0.02)
        result = campaign.ramp_packet(config, trial, [baseline], [candidate], baseline_gain)
        self.assertEqual(result["test_cases"], [])
        candidate["cross_track_rms_m"] = 0.008
        result = campaign.ramp_packet(config, trial, [baseline], [candidate], baseline_gain)
        self.assertEqual(len(result["test_cases"]), 16)
        self.assertEqual(result["baseline"], baseline_gain)

    def test_unsafe_candidate_is_not_proposed(self):
        trial = SimpleNamespace(number=1, params={"accel_rpm_s": 100, "brake_rpm_s": 80})
        config = {"campaign_id": "test", "cruise_rpm": 120, "distance_m": 3}
        baseline = dict(score=5, failed=False, stop_time_s=5, stop_error_m=0,
                        peak_lateral_m=0, peak_yaw_deg=0, peak_wheel_rpm=120)
        candidate = dict(baseline, score=4, peak_wheel_rpm=130)
        self.assertEqual(campaign.ramp_packet(config, trial, [baseline], [candidate])["test_cases"], [])


if __name__ == "__main__":
    unittest.main()
