"""Unit tests for v3_macro_review (Option A + Structured Output + Ablation triggers)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import v3_macro_review as mr


class MacroReviewTest(unittest.TestCase):
    def test_pegged_detection_catches_t282_style_bounds(self):
        space = {
            "kp_xy": [2.0, 5.0],
            "kp_yaw": [2.0, 3.5],
            "lead_time_s": [0.025, 0.065],
            "kv_accel_ff_s": [0.0, 0.035],
            "kd_end_s": [0.0, 0.12],
        }
        best = {"kp_xy": 4.75, "kp_yaw": 3.5, "lead_time_s": 0.06, "kv_accel_ff_s": 0.035, "kd_end_s": 0.12}
        pegged = mr.detect_pegged(best, space)
        names = {p["name"] for p in pegged}
        self.assertEqual(names, {"kp_yaw", "kv_accel_ff_s", "kd_end_s"})
        self.assertTrue(all(p["bound"] == "max" for p in pegged))

    def test_triggers_and_local_fallback_markdown(self):
        pegged = [{"name": "kp_yaw", "value": 3.5, "bound": "max"}, {"name": "kd_end_s", "value": 0.12, "bound": "max"}]
        triggers = mr.audit_triggers(
            pegged=pegged,
            loss_history=[4.730, 4.700, 4.686],
            failure_rate=0.25,
            est_err_mm=12.0,
            total_err_mm=20.0,
        )
        self.assertEqual(len(triggers), 4)
        ctx = mr.build_architecture_context(
            arch_name="v3_central_rt",
            search_space={"kp_xy": [3.0, 12.0], "kp_yaw": [3.0, 12.0]},
            best_params={"kp_xy": 12.0, "kp_yaw": 12.0},
            frozen_assumptions={"rig": "stowed_rollers"},
        )
        self.assertEqual(len(ctx["pegged_parameters_detected"]), 2)
        self.assertIn("robot_constants", ctx["canonical_excerpt"])
        audit = mr.run_macro_audit({"architecture_context": ctx, "triggers": triggers}, api_key="")
        self.assertEqual(audit["verdict"], "expand_search_space")
        md = mr.format_audit_markdown(audit, triggers)
        self.assertIn("巨視的アーキテクチャ監査", md)
        self.assertIn("kp_xy=12.0", md)


if __name__ == "__main__":
    unittest.main()
