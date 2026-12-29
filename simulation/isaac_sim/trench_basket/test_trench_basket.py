"""CPU unit tests for trench_basket state machine, LiDAR perception/guards, and reporting."""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import numpy as np

from simulation.match_strategy.displaced import LOOK_BACK, home, plus
from simulation.match_strategy.geometry import LANES

from .config import CARGO_THREE, OpponentObstacle, TrialConfig, build_benchmark_scenarios
from .perception import run_lidar_remeasurement
from .planner import (
    Phase,
    build_grasp_and_exit_segments,
    build_safe_abort_segments,
    build_scan_segments,
    plan_recovery_from_estimate,
)
from .report import aggregate_results, write_csv, write_readme, write_review_html


class TestTrenchBasketPerceptionAndGuards(unittest.TestCase):
    def _scan_pose(self, lane_index: int = 0) -> tuple[float, float, float]:
        g = LANES[lane_index]
        sx, sy, sa_deg = g["stage"]
        return (sx - LOOK_BACK, sy, math.radians(sa_deg) + math.pi)

    def test_clean_displaced_basket_lidar_fix(self):
        cfg = TrialConfig(
            name="test_clean",
            description="clean displaced",
            lane_index=0,
            dx_mm=-30.0,
            dy_mm=240.0,
            yaw_deg=25.0,
            cargo_balls=CARGO_THREE,
            seed=26122899,
        )
        g = LANES[0]
        true_xy = plus(home(g), (cfg.dx_mm * 0.001, cfg.dy_mm * 0.001))
        nom = self._scan_pose(0)
        # Small realistic 3-wheel residual error at scan hold
        actual = (nom[0] + 0.003, nom[1] - 0.002, nom[2] + math.radians(0.3))
        rep = run_lidar_remeasurement(actual, nom, true_xy, cfg)
        self.assertTrue(rep.accepted, f"Expected accepted fix, got abort={rep.abort_reason}")
        self.assertIsNotNone(rep.estimated_xy)
        self.assertIsNotNone(rep.error_mm)
        self.assertLess(rep.error_mm, 6.0)
        self.assertFalse(rep.opponent_detected)
        self.assertGreater(len(rep.scan_points_xy), 50)

    def test_occluder_floor_ball_triggers_safe_abort(self):
        cfg = TrialConfig(
            name="test_occ",
            description="occluded",
            lane_index=0,
            dx_mm=-20.0,
            dy_mm=180.0,
            occluder_ball_rel_m=(-0.205, -0.045),
            seed=26122812,
            expected_outcome="safe_abort",
        )
        g = LANES[0]
        true_xy = plus(home(g), (cfg.dx_mm * 0.001, cfg.dy_mm * 0.001))
        nom = self._scan_pose(0)
        rep = run_lidar_remeasurement(nom, nom, true_xy, cfg)
        self.assertFalse(rep.accepted)
        self.assertIn(rep.abort_reason, ("occluded_or_foreign", "no_basket_fix"))

    def test_moving_basket_rejected_as_stale_fix(self):
        cfg = TrialConfig(
            name="test_moving",
            description="moving basket",
            lane_index=0,
            dx_mm=0.0,
            dy_mm=150.0,
            basket_moving_mm=20.0,
            seed=26122813,
            expected_outcome="safe_abort",
        )
        g = LANES[0]
        true_xy = plus(home(g), (cfg.dx_mm * 0.001, cfg.dy_mm * 0.001))
        nom = self._scan_pose(0)
        rep = run_lidar_remeasurement(nom, nom, true_xy, cfg)
        self.assertFalse(rep.accepted)
        self.assertEqual(rep.abort_reason, "no_basket_fix")

    def test_opponent_in_corridor_detected_and_aborted(self):
        cfg = TrialConfig(
            name="test_opp",
            description="opponent in corridor",
            lane_index=0,
            dx_mm=0.0,
            dy_mm=120.0,
            opponent=OpponentObstacle(x_m=3.20, y_m=LANES[0]["y"], radius_m=0.36),
            seed=26122815,
            expected_outcome="safe_abort",
        )
        g = LANES[0]
        true_xy = plus(home(g), (cfg.dx_mm * 0.001, cfg.dy_mm * 0.001))
        nom = self._scan_pose(0)
        rep = run_lidar_remeasurement(nom, nom, true_xy, cfg)
        self.assertFalse(rep.accepted)
        self.assertTrue(rep.opponent_detected)
        self.assertEqual(rep.abort_reason, "corridor_blocked_by_opponent")

    def test_opponent_in_adjacent_lane_does_not_false_abort(self):
        cfg = TrialConfig(
            name="test_opp_adj",
            description="opponent adjacent lane",
            lane_index=0,
            dx_mm=-15.0,
            dy_mm=180.0,
            opponent=OpponentObstacle(x_m=3.40, y_m=LANES[1]["y"], radius_m=0.36),
            seed=26122811,
        )
        g = LANES[0]
        true_xy = plus(home(g), (cfg.dx_mm * 0.001, cfg.dy_mm * 0.001))
        nom = self._scan_pose(0)
        rep = run_lidar_remeasurement(nom, nom, true_xy, cfg)
        self.assertTrue(rep.accepted, f"Unexpected abort: {rep.abort_reason}")
        self.assertFalse(rep.opponent_detected)


class TestPlannerAndStateMachine(unittest.TestCase):
    def test_oblique_plan_and_segment_continuity(self):
        g = LANES[0]
        est = plus(home(g), (-0.030, 0.260))
        plan, err = plan_recovery_from_estimate(0, est, uncertainty_m=0.005)
        self.assertIsNone(err)
        self.assertIsNotNone(plan)
        self.assertGreater(abs(math.degrees(plan.angle)), 15.0)

        scan_segs = build_scan_segments(0)
        exec_segs = build_grasp_and_exit_segments(0, plan)
        all_segs = scan_segs + exec_segs
        self.assertEqual(all_segs[0].phase, Phase.ENTRY_SETTLE)
        self.assertEqual(all_segs[-1].phase, Phase.EXIT_TRENCH)

        # Verify base pose continuity across consecutive segments
        for a, b in zip(all_segs, all_segs[1:]):
            p_end, v_end = a.eval_base(a.duration)
            p_start, v_start = b.eval_base(0.0)
            np.testing.assert_allclose(p_end, p_start, atol=1e-6)
            np.testing.assert_allclose(v_end, np.zeros(3), atol=1e-6)
            np.testing.assert_allclose(v_start, np.zeros(3), atol=1e-6)

    def test_margin_guard_rejects_extreme_corner_with_10mm_uncertainty(self):
        g = LANES[0]
        est = plus(home(g), (-0.045, 0.325))
        plan, err = plan_recovery_from_estimate(0, est, uncertainty_m=0.010)
        self.assertIsNone(plan)
        self.assertEqual(err, "margin_insufficient")

    def test_safe_abort_segments_return_to_staging(self):
        g = LANES[0]
        curr = np.array([g["stage"][0] - LOOK_BACK, g["stage"][1], math.radians(g["stage"][2]) + math.pi])
        segs = build_safe_abort_segments(0, curr)
        self.assertEqual(segs[-1].phase, Phase.ABORTED)
        p_end, _ = segs[-1].eval_base(segs[-1].duration)
        np.testing.assert_allclose(p_end[:2], g["stage"][:2], atol=1e-6)

    def test_benchmark_scenario_suite_and_report_generation(self):
        scenarios = build_benchmark_scenarios()
        self.assertGreaterEqual(len(scenarios), 12)
        self.assertEqual(sum(1 for s in scenarios if s.record_video), 1)
        self.assertGreaterEqual(sum(1 for s in scenarios if s.expected_outcome == "safe_abort"), 4)

        mock_trials = [
            {
                "name": "s1",
                "description": "ok",
                "lane": 1,
                "dx_mm": -30.0,
                "dy_mm": 260.0,
                "yaw_deg": 35.0,
                "cargo_count": 3,
                "occluder": False,
                "opponent": None,
                "basket_moving_mm": 0.0,
                "range_bias": 0.02,
                "expected_outcome": "success",
                "outcome": "success",
                "matched_expectation": True,
                "abort_reason": None,
                "failure_reason": None,
                "elapsed_sim_s": 24.5,
                "lidar_error_mm": 1.8,
                "oblique_yaw_deg": 23.4,
                "grasp_radial_mm": 2.1,
                "grasp_tangent_deg": 0.6,
                "peak_xy_err_mm": 8.2,
                "peak_yaw_err_deg": 1.4,
                "peak_tilt_deg": 0.4,
                "peak_current_raw": 4200.0,
                "min_wood_clearance_mm": 22.0,
                "final_head_margin_mm": 45.0,
                "cargo_contained": True,
                "exit_clearance_mm": 120.0,
            },
            {
                "name": "g1",
                "description": "abort",
                "lane": 1,
                "dx_mm": -20.0,
                "dy_mm": 180.0,
                "yaw_deg": 0.0,
                "cargo_count": 3,
                "occluder": True,
                "opponent": None,
                "basket_moving_mm": 0.0,
                "range_bias": 0.02,
                "expected_outcome": "safe_abort",
                "outcome": "safe_abort",
                "matched_expectation": True,
                "abort_reason": "occluded_or_foreign",
                "failure_reason": None,
                "elapsed_sim_s": 6.2,
                "lidar_error_mm": None,
                "oblique_yaw_deg": None,
                "grasp_radial_mm": None,
                "grasp_tangent_deg": None,
                "peak_xy_err_mm": 6.1,
                "peak_yaw_err_deg": 1.1,
                "peak_tilt_deg": 0.3,
                "peak_current_raw": 3800.0,
                "min_wood_clearance_mm": 40.0,
                "final_head_margin_mm": None,
                "cargo_contained": True,
                "exit_clearance_mm": 120.0,
            },
        ]
        res = aggregate_results(mock_trials)
        self.assertEqual(res["success_count"], 1)
        self.assertEqual(res["safe_abort_count"], 1)
        self.assertEqual(res["failure_count"], 0)

        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            write_csv(mock_trials, p / "trials.csv")
            write_review_html(res, p / "review.html", video_filename="demo.mp4")
            write_readme(res, p, video_filename="demo.mp4")
            self.assertTrue((p / "trials.csv").is_file())
            self.assertTrue((p / "review.html").is_file())
            self.assertTrue((p / "README.md").is_file())
            self.assertIn("demo.mp4", (p / "review.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
