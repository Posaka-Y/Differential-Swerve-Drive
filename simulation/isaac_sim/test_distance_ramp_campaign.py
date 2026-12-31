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

    def test_s_curve_profile_is_backward_compatible_smooth_and_monotone(self):
        # s_curve_s=0.0 matches legacy linear ramp exactly.
        for t in (0.0, 0.1, 0.5, 1.5, 5.0):
            for rem in (0.0, 0.02, 0.2, 3.0):
                self.assertEqual(distance_rpm(120, t, rem), distance_rpm(120, t, rem, s_curve_s=0.0))
        # S-curve softens initial launch (lower rpm at t=0.1s) and reaches cruise smoothly.
        self.assertLess(distance_rpm(120, 0.1, 3.0, accel_rpm_s=90, s_curve_s=0.3),
                        distance_rpm(120, 0.1, 3.0, accel_rpm_s=90, s_curve_s=0.0))
        launch_vals = [distance_rpm(120, i * 0.05, 10.0, accel_rpm_s=90, s_curve_s=0.3) for i in range(60)]
        self.assertTrue(all(a <= b + 1e-12 for a, b in zip(launch_vals, launch_vals[1:])))
        self.assertEqual(launch_vals[-1], 120.0)
        # S-curve braking is continuous and monotone in remaining distance, landing on APPROACH_RPM at d=0.
        brake_vals = [distance_rpm(120, 10.0, d / 1000.0, brake_rpm_s=70, s_curve_s=0.3) for d in range(0, 500, 5)]
        self.assertAlmostEqual(brake_vals[0], 10.0, places=9)
        self.assertTrue(all(a <= b + 1e-12 for a, b in zip(brake_vals, brake_vals[1:])))
        self.assertLess(distance_rpm(120, 10.0, 0.02, brake_rpm_s=70, s_curve_s=0.3),
                        distance_rpm(120, 10.0, 0.02, brake_rpm_s=70, s_curve_s=0.0))

    def test_s_curve_campaign_search_selects_feasible_s_curve_candidate(self):
        optuna.logging.set_verbosity(optuna.logging.WARNING)
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)

            def simulate(folder, label, cases, config, timeout=240):
                plan = folder / "test-plan.json"
                plan.write_text(json.dumps(cases))
                cases = load_cases(plan)
                s_curve = cases[0].get("s_curve_s", 0.0)
                accel = cases[0]["accel_rpm_s"]
                # High accel without S-curve violates lateral; with S-curve >= 0.10 it becomes feasible and improves score.
                lat = 0.010 if (accel > 85 and s_curve < 0.08) else 0.002
                score = 9.5 if (accel >= 88 and s_curve >= 0.10) else 10.5
                return [
                    dict(case, score=score, failed=False, stop_time_s=9.0, stop_error_m=0.003,
                         peak_lateral_m=lat, peak_yaw_deg=0.2, peak_wheel_rpm=124.0, wheel_rpm_p99=122.0)
                    for case in cases
                ]

            args = SimpleNamespace(
                directory=directory, calibration=None, usd=directory, library=directory,
                device="cuda:0", duration=12, stop=1, seed=12, envs=6, batch_size=2,
                objective="distance-ramp", cruise_rpm=120, distance_m=3, hours=0.05,
                trials=12, s_curve_max=0.5, plateau_window=20, plateau_delta=0.003,
                monitor_every=0, monitor_minutes=0, wait_for_gpu=None,
            )
            with patch.object(campaign, "inputs", return_value={}), patch.object(
                campaign, "run_batch", side_effect=simulate
            ):
                campaign.night(args)
            packet = json.loads((directory / "day-tests.json").read_text())
            self.assertTrue(packet["simulation_holdout"]["improved"])
            self.assertEqual(packet["baseline"]["s_curve_s"], 0.0)
            self.assertGreaterEqual(packet["candidate"]["s_curve_s"], 0.10)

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
                             ["gpt-6.2-sol", "gpt-6.3-astra"])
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

    def test_constrained_search_prefers_feasible_over_lower_score_infeasible(self):
        optuna.logging.set_verbosity(optuna.logging.WARNING)
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            seen_constraints_funcs = []
            real_tpe = optuna.samplers.TPESampler

            def spy_tpe(*args, **kwargs):
                if "seed" in kwargs:
                    seen_constraints_funcs.append(kwargs.get("constraints_func"))
                return real_tpe(*args, **kwargs)

            def simulate(folder, label, cases, config, timeout=240):
                gain = cases[0]["lateral_gain_deg_per_m"]
                # gain=25 has the lowest score (1.0) but violates peak_wheel_rpm (+9.0 > 3.0) and stop_time_s (+0.5 > 0.05).
                # gain=10 is feasible and improves score (2.0 < 3.0 baseline).
                if abs(gain - 25.0) < 1e-6:
                    return [
                        dict(case, score=1.0, failed=False, stop_time_s=9.5, stop_error_m=0.015,
                             peak_lateral_m=0.01, peak_yaw_deg=0.2, peak_wheel_rpm=129.0,
                             cross_track_rms_m=0.005, estimate_peak_error_m=0.005)
                        for case in cases
                    ]
                if abs(gain - 10.0) < 1e-6:
                    return [
                        dict(case, score=2.0, failed=False, stop_time_s=9.02, stop_error_m=0.004,
                             peak_lateral_m=0.009, peak_yaw_deg=0.1, peak_wheel_rpm=121.0,
                             cross_track_rms_m=0.004, estimate_peak_error_m=0.004)
                        for case in cases
                    ]
                if abs(gain) < 1e-6:
                    return [
                        dict(case, score=3.0, failed=False, stop_time_s=9.0, stop_error_m=0.005,
                             peak_lateral_m=0.01, peak_yaw_deg=0.2, peak_wheel_rpm=120.0,
                             cross_track_rms_m=0.008, estimate_peak_error_m=0.005)
                        for case in cases
                    ]
                return [
                    dict(case, score=2.5, failed=False, stop_time_s=9.3, stop_error_m=0.012,
                         peak_lateral_m=0.02, peak_yaw_deg=0.8, peak_wheel_rpm=126.0,
                         cross_track_rms_m=0.007, estimate_peak_error_m=0.012)
                    for case in cases
                ]

            args = SimpleNamespace(
                directory=directory, calibration=None, usd=directory, library=directory, f405_library=directory,
                device="cuda:0", duration=14, stop=1, seed=7, envs=8, batch_size=2,
                objective="translation", cruise_rpm=120, distance_m=3, hours=0.05,
                trials=9, baseline_lateral_gain=0.0, plateau_window=20, plateau_delta=0.003,
                monitor_every=0, monitor_minutes=0, wait_for_gpu=None,
            )
            with patch.object(campaign, "inputs", return_value={}), patch.object(
                campaign, "digest", return_value="deadbeef"
            ), patch.object(
                campaign, "run_batch", side_effect=simulate
            ), patch.object(
                optuna.samplers, "TPESampler", side_effect=spy_tpe
            ):
                campaign.night(args)

            # All waves in translation mode must pass constraints_func to TPESampler.
            self.assertTrue(seen_constraints_funcs)
            self.assertTrue(all(fn is campaign.trial_constraints for fn in seen_constraints_funcs))

            study = optuna.load_study(study_name="night", storage=f"sqlite:///{directory / 'study.sqlite3'}")
            enqueued_gains = [t.params["lateral_gain_deg_per_m"] for t in study.trials[:7]]
            self.assertEqual(enqueued_gains, [0.0, 5.0, 10.0, 15.0, 25.0, 50.0, 100.0])

            # Trial for gain=25 has lower score than gain=10, but must be marked infeasible.
            t_infeasible = next(t for t in study.trials if abs(t.params["lateral_gain_deg_per_m"] - 25.0) < 1e-6)
            t_feasible = next(t for t in study.trials if abs(t.params["lateral_gain_deg_per_m"] - 10.0) < 1e-6)
            self.assertLess(t_infeasible.value, t_feasible.value)
            self.assertFalse(campaign.is_feasible_trial(t_infeasible))
            self.assertTrue(campaign.is_feasible_trial(t_feasible))
            self.assertGreater(campaign.trial_constraints(t_infeasible)[1], 0.0)  # stop_time_s violation
            self.assertTrue(all(c <= 0.0 for c in campaign.trial_constraints(t_feasible)))

            # Selected candidate for holdout must be the feasible trial (gain=10), not gain=25.
            packet = json.loads((directory / "day-tests.json").read_text())
            self.assertEqual(packet["candidate"], {"lateral_gain_deg_per_m": 10.0})
            self.assertTrue(packet["simulation_holdout"]["improved"])

    def test_select_best_trial_fallback_to_least_violation_when_none_feasible(self):
        # All infeasible: trial 1 has lowest score (0.5) but huge violation; trial 2 has smallest violation.
        t1 = SimpleNamespace(number=1, value=0.5, user_attrs={"constraints": [0.0, 0.5, 0.0, 0.0, 0.0, 9.0]})
        t2 = SimpleNamespace(number=2, value=2.0, user_attrs={"constraints": [0.0, 0.01, 0.0, 0.0, 0.0, 0.0]})
        t3 = SimpleNamespace(number=3, value=1.0, user_attrs={"constraints": [1.0, 1000.0, 1000.0, 1000.0, 1000.0, 1000.0]})
        selected = campaign.select_best_trial([t1, t2, t3], ramps=True, objective="distance-ramp")
        self.assertEqual(selected.number, 2)

    def test_wheel_rpm_p99_ignores_1ms_contact_spike_but_rejects_sustained_overspeed(self):
        trial = SimpleNamespace(number=1, params={"accel_rpm_s": 90, "brake_rpm_s": 80})
        config = {"campaign_id": "test", "cruise_rpm": 120, "distance_m": 3}
        baseline = dict(score=5, failed=False, stop_time_s=5, stop_error_m=0,
                        peak_lateral_m=0, peak_yaw_deg=0, peak_wheel_rpm=145.0, wheel_rpm_p99=130.0)
        # 1 ms contact spike jumps +55 rpm, while p99 stays within +3.0 rpm -> feasible.
        spike_only = dict(baseline, score=4, peak_wheel_rpm=200.0, wheel_rpm_p99=131.0)
        self.assertTrue(all(c <= 0.0 for c in campaign.paired_constraints([baseline], [spike_only], "distance-ramp")))
        self.assertTrue(campaign.ramp_packet(config, trial, [baseline], [spike_only])["simulation_holdout"]["improved"])
        # Sustained overspeed exceeds p99 tolerance (+5.0 > +3.0 rpm) -> infeasible.
        sustained = dict(baseline, score=4, peak_wheel_rpm=145.0, wheel_rpm_p99=135.0)
        self.assertGreater(campaign.paired_constraints([baseline], [sustained], "distance-ramp")[5], 0.0)
        self.assertFalse(campaign.ramp_packet(config, trial, [baseline], [sustained])["simulation_holdout"]["improved"])

        # Exact 0.05 s step difference with IEEE-754 rounding (~7e-16) must stay feasible.
        exact_step = dict(baseline, score=4, stop_time_s=9.45 + 0.05 + 7.1e-16)
        base_step = dict(baseline, stop_time_s=9.45)
        self.assertTrue(all(c <= 0.0 for c in campaign.paired_constraints([base_step], [exact_step], "distance-ramp")))
        self.assertTrue(campaign.ramp_packet(config, trial, [base_step], [exact_step])["simulation_holdout"]["improved"])

    def test_command_scale_mode_remains_unconstrained(self):
        optuna.logging.set_verbosity(optuna.logging.WARNING)
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            seen_constraints_funcs = []
            real_tpe = optuna.samplers.TPESampler

            def spy_tpe(*args, **kwargs):
                if "seed" in kwargs:
                    seen_constraints_funcs.append(kwargs.get("constraints_func"))
                return real_tpe(*args, **kwargs)

            def simulate(folder, label, cases, config, timeout=240):
                return [
                    dict(case, score=abs(case["command_scale"] - 1.05) + 1.0, failed=False)
                    for case in cases
                ]

            args = SimpleNamespace(
                directory=directory, calibration=None, usd=directory, library=directory,
                device="cpu", duration=1.2, stop=0.5, seed=3, envs=6, batch_size=2,
                objective="command-scale", cruise_rpm=120, distance_m=3, hours=0.05,
                trials=4, plateau_window=20, plateau_delta=0.003,
                monitor_every=0, monitor_minutes=0, wait_for_gpu=None,
            )
            with patch.object(campaign, "inputs", return_value={}), patch.object(
                campaign, "run_batch", side_effect=simulate
            ), patch.object(
                optuna.samplers, "TPESampler", side_effect=spy_tpe
            ):
                campaign.night(args)

            self.assertTrue(seen_constraints_funcs)
            self.assertTrue(all(fn is None for fn in seen_constraints_funcs))
            packet = json.loads((directory / "day-tests.json").read_text())
            self.assertIn("command_scale", packet)


if __name__ == "__main__":
    unittest.main()
