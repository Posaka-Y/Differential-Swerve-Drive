"""Unit and end-to-end tests for tools/reopen_calib."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import tempfile
import unittest
from pathlib import Path

from tools.reopen_calib.cli import main as cli_main
from tools.reopen_calib.gyro_scale import identify_gyro_scale
from tools.reopen_calib.hand_eye_check import identify_hand_eye
from tools.reopen_calib.io_loaders import load_table_records
from tools.reopen_calib.linalg import eig_sym_2x2, irls_huber, solve_linear
from tools.reopen_calib.rehearsal import (
    evaluate_rehearsal_accuracy,
    generate_rehearsal_dataset,
    write_minimal_json_mcap,
)
from tools.reopen_calib.rolling_resistance import identify_rolling_resistance
from tools.reopen_calib.suction_envelope import identify_suction_envelope

REPO_ROOT = Path(__file__).resolve().parents[2]


class TestLinalg(unittest.TestCase):
    def test_solve_linear_and_eig2x2(self) -> None:
        x = solve_linear([[3.0, 1.0], [1.0, 2.0]], [9.0, 8.0])
        self.assertAlmostEqual(x[0], 2.0, places=9)
        self.assertAlmostEqual(x[1], 3.0, places=9)

        (l1, l2), (v1, v2) = eig_sym_2x2(5.0, 2.0, 2.0)
        self.assertAlmostEqual(l1, 1.0, places=9)
        self.assertAlmostEqual(l2, 6.0, places=9)
        self.assertAlmostEqual(v1[0] * v2[0] + v1[1] * v2[1], 0.0, places=9)

    def test_irls_huber_rejects_gross_outliers(self) -> None:
        xs = [float(i) for i in range(25)]
        A = [[1.0, x] for x in xs]
        b = [2.5 + 1.8 * x for x in xs]
        b[5] += 80.0
        b[17] -= 95.0
        params, _, weights = irls_huber(A, b)
        self.assertAlmostEqual(params[0], 2.5, delta=0.1)
        self.assertAlmostEqual(params[1], 1.8, delta=0.02)
        self.assertLess(weights[5], 0.1)
        self.assertLess(weights[17], 0.1)


class TestIoLoaders(unittest.TestCase):
    def test_csv_jsonl_mcap_loaders(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            csv_p = root / "a.csv"
            csv_p.write_text("t_s,x_m\n0.0,1.0\n0.1,nan\n", encoding="utf-8")
            rows, meta = load_table_records(csv_p)
            self.assertEqual(len(rows), 2)
            self.assertEqual(meta["format"], "csv")

            jsonl_p = root / "b.jsonl"
            jsonl_p.write_text(
                '{"t": 0.0, "topic": "/ball", "data": {"x_m": 0.1}}\n'
                'not-json\n'
                '{"t": 0.1, "topic": "/other", "data": {"x_m": 0.2}}\n',
                encoding="utf-8",
            )
            jrows, jmeta = load_table_records(jsonl_p, topic_filter=["/ball"])
            self.assertEqual(len(jrows), 1)
            self.assertEqual(jmeta["malformed_lines"], 1)

            mcap_p = root / "c.mcap"
            write_minimal_json_mcap(
                mcap_p,
                "/f405/imu",
                [(1_000_000_000, {"gyro_z_rad_s": 0.5}), (1_010_000_000, {"gyro_z_rad_s": 0.6})],
            )
            mrows, mmeta = load_table_records(mcap_p, topic_filter=["/f405/imu"])
            self.assertEqual(len(mrows), 2)
            self.assertAlmostEqual(mrows[1]["t_s"], 0.01, places=5)
            self.assertEqual(mmeta["format"], "mcap")


class TestCalibrationModules(unittest.TestCase):
    def test_rolling_resistance_truth_and_outlier_resilience(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            gt = generate_rehearsal_dataset(root, seed=101)
            res = identify_rolling_resistance(root / "rolling.csv")
            self.assertTrue(res["gate_pass"])
            self.assertGreater(res["data_quality"]["dropped_missing"], 0)
            self.assertGreater(res["data_quality"]["rejected_outlier_samples"], 0)
            self.assertAlmostEqual(
                res["parameters"]["rolling_decel_m_s2"],
                gt["rolling"]["rolling_decel_m_s2"],
                delta=0.03,
            )
            self.assertLess(res["validation"]["holdout_stop_rmse_mm"], 40.0)

    def test_suction_envelope_anisotropic_and_safe_margin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            gt = generate_rehearsal_dataset(root, seed=202)
            res = identify_suction_envelope(root / "suction.csv")
            self.assertTrue(res["gate_pass"])
            self.assertEqual(res["parameters"]["model_type"], "anisotropic_quadratic_logistic")
            self.assertGreater(res["parameters"]["anisotropy_ratio"], 1.1)
            self.assertAlmostEqual(
                res["parameters"]["r_safe_90_mm"],
                gt["suction"]["r_safe_90_mm"],
                delta=2.0,
            )
            self.assertGreaterEqual(res["validation"]["holdout_accuracy"], 0.80)

    def test_gyro_scale_mcap_and_auto_segmentation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            gt = generate_rehearsal_dataset(root, seed=303)
            res = identify_gyro_scale(root / "gyro.mcap")
            self.assertTrue(res["gate_pass"])
            self.assertGreater(res["data_quality"]["rejected_spikes"], 0)
            self.assertAlmostEqual(
                res["parameters"]["scale_factor"],
                gt["gyro"]["scale_factor"],
                delta=0.0025,
            )
            self.assertLess(
                res["validation"]["cal_holdout_rmse_deg"],
                res["validation"]["raw_holdout_rmse_deg"] * 0.15,
            )

            # Also verify auto-segmentation when no segment_id / known_angle_deg are provided
            raw_csv = root / "gyro_raw.csv"
            with raw_csv.open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["t_s", "gyro_z_rad_s"])
                t = 0.0
                dt = 0.01
                for _ in range(100):
                    w.writerow([f"{t:.4f}", "0.005"])
                    t += dt
                for k in range(6):
                    sign = 1.0 if k % 2 == 0 else -1.0
                    dur = 2.0
                    for j in range(int(dur / dt) + 1):
                        tau = j * dt
                        w_true = (math.pi * sign / dur) * (1.0 - math.cos(math.tau * tau / dur))
                        w.writerow([f"{t:.4f}", f"{w_true / 1.02 + 0.005:.6f}"])
                        t += dt
                    for _ in range(60):
                        w.writerow([f"{t:.4f}", "0.005"])
                        t += dt
            auto_res = identify_gyro_scale(raw_csv)
            self.assertTrue(auto_res["gate_pass"])
            self.assertAlmostEqual(auto_res["parameters"]["scale_factor"], 1.02, delta=0.003)

    def test_hand_eye_check_7param_recovery_and_outlier_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            gt = generate_rehearsal_dataset(root, seed=404)
            res = identify_hand_eye(root / "hand_eye.jsonl")
            self.assertTrue(res["gate_pass"])
            self.assertGreaterEqual(res["data_quality"]["downweighted_outlier_poses"], 2)
            self.assertAlmostEqual(
                res["parameters"]["mount_offset_r_mm"],
                gt["hand_eye"]["mount_offset_r_mm"],
                delta=0.8,
            )
            self.assertAlmostEqual(
                res["parameters"]["theta_zero_offset_deg"],
                gt["hand_eye"]["theta_zero_offset_deg"],
                delta=0.25,
            )
            self.assertLess(res["validation"]["cal_holdout_rmse_mm"], 2.0)


class TestEndToEndCli(unittest.TestCase):
    def test_rehearsal_and_run_cli_do_not_modify_repo_configs(self) -> None:
        robot_cfg = REPO_ROOT / "config" / "robot_constants.json"
        cam_cfg = REPO_ROOT / "config" / "camera_calibration.json"
        before_hashes = {
            p: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (robot_cfg, cam_cfg)
        }

        with tempfile.TemporaryDirectory() as td:
            out_reh = Path(td) / "rehearsal_out"
            rc = cli_main(["rehearsal", "--output-dir", str(out_reh), "--strict"])
            self.assertEqual(rc, 0)

            cand = json.loads((out_reh / "candidate_sim_params.json").read_text(encoding="utf-8"))
            summary = json.loads((out_reh / "validation_summary.json").read_text(encoding="utf-8"))
            acc = json.loads((out_reh / "rehearsal_accuracy.json").read_text(encoding="utf-8"))
            html_txt = (out_reh / "comparison_report.html").read_text(encoding="utf-8")

            self.assertFalse(cand["auto_apply"])
            self.assertTrue(cand["all_gates_pass"])
            self.assertTrue(summary["all_gates_pass"])
            self.assertTrue(acc["all_recovery_pass"])
            self.assertIn("CANDIDATE ONLY", html_txt)
            self.assertIn("<svg", html_txt)

            # Also verify `run --input-dir` on the generated synthetic inputs
            out_run = Path(td) / "run_out"
            rc2 = cli_main([
                "run",
                "--input-dir",
                str(out_reh / "synthetic_inputs"),
                "--output-dir",
                str(out_run),
                "--strict",
            ])
            self.assertEqual(rc2, 0)
            self.assertTrue((out_run / "comparison_report.html").exists())

        after_hashes = {
            p: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (robot_cfg, cam_cfg)
        }
        self.assertEqual(before_hashes, after_hashes)


if __name__ == "__main__":
    unittest.main()
