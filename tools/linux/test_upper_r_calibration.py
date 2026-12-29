"""Unit tests for R-axis CAD model coordinate estimator (upper_r_calibration.py)."""

from __future__ import annotations

import csv
import math
import tempfile
import unittest
from pathlib import Path

from upper_r_calibration import (
    DEFAULT_LIMITS_JSON,
    LIMIT_J505_RETRACT_BIT,
    LIMIT_J506_EXTEND_BIT,
    M2006_COUNTS_PER_ROTOR_REV,
    M2006_REDUCTION,
    ManualR,
    PINION_RADIUS_MM,
    RCadLimits,
    load_cad_r_contacts,
    replay_live_csv,
    rotor_counts_to_mm,
)


class UpperRCalibrationTests(unittest.TestCase):
    def test_load_cad_contacts_matches_profile(self) -> None:
        cad = load_cad_r_contacts(DEFAULT_LIMITS_JSON)
        self.assertAlmostEqual(cad.j505_retract_mm, 306.336, places=3)
        self.assertAlmostEqual(cad.j506_extend_mm, -66.690, places=3)
        self.assertAlmostEqual(cad.stroke_mm, 373.026, places=3)

    def test_rotor_counts_to_mm_matches_m2006_18mm_pinion(self) -> None:
        counts_per_output_rev = M2006_COUNTS_PER_ROTOR_REV * M2006_REDUCTION
        travel_mm = rotor_counts_to_mm(counts_per_output_rev)
        self.assertAlmostEqual(travel_mm, 2.0 * math.pi * PINION_RADIUS_MM, places=6)

    def test_uncalibrated_returns_none_until_settled_contact(self) -> None:
        tracker = ManualR(confirm_samples=2, max_settle_vel_mm_s=10.0)
        self.assertIsNone(tracker.update(0.0, 0, vel_mm_s=0.0))
        # High speed contact must not confirm
        self.assertIsNone(tracker.update(0.0, LIMIT_J505_RETRACT_BIT, vel_mm_s=25.0))
        # First settled sample still pending
        self.assertIsNone(tracker.update(0.0, LIMIT_J505_RETRACT_BIT, vel_mm_s=2.0))
        # Second settled sample confirms J505
        est = tracker.update(0.2, LIMIT_J505_RETRACT_BIT, vel_mm_s=0.0)
        self.assertIsNotNone(est)
        assert est is not None
        self.assertAlmostEqual(tracker.j505_raw_mm or 0.0, 0.1, places=6)
        self.assertAlmostEqual(est, 306.436, places=3)

    def test_extend_positive_dir_sign_minus_one(self) -> None:
        cad = RCadLimits(306.336, -66.690)
        tracker = ManualR(cad, raw_increases_toward_retract=False, confirm_samples=1)
        # Hit J505 RETRACT at raw=0.0, then extend (+raw) by 100 mm
        self.assertAlmostEqual(tracker.update(0.0, LIMIT_J505_RETRACT_BIT, 0.0) or 0.0, 306.336, places=3)
        self.assertAlmostEqual(tracker.update(100.0, 0, 50.0) or 0.0, 206.336, places=3)
        self.assertAlmostEqual(tracker.extend_mm(100.0) or 0.0, 100.0, places=3)
        # Hit J506 EXTEND at raw=374.1 mm -> two-point calibration activates
        est_j506 = tracker.update(374.1, LIMIT_J506_EXTEND_BIT, 0.0)
        self.assertAlmostEqual(est_j506 or 0.0, -66.690, places=3)
        self.assertTrue(tracker.has_both_endpoints)
        self.assertAlmostEqual(tracker.measured_stroke_mm or 0.0, 374.1, places=3)
        self.assertLess(tracker.scale, 0.0)

    def test_two_point_calibration_retract_positive_and_validation(self) -> None:
        cad = RCadLimits(306.336, -66.690)
        tracker = ManualR(cad, raw_increases_toward_retract=True, confirm_samples=1)
        tracker.update(0.0, LIMIT_J505_RETRACT_BIT, 0.0)
        tracker.update(-374.04, LIMIT_J506_EXTEND_BIT, 0.0)
        self.assertAlmostEqual(tracker.estimate(0.0) or 0.0, 306.336, places=3)
        self.assertAlmostEqual(tracker.estimate(-374.04) or 0.0, -66.690, places=3)
        # Midpoint
        mid = tracker.estimate(-374.04 / 2.0)
        self.assertAlmostEqual(mid or 0.0, (306.336 - 66.690) / 2.0, places=3)

        # Out-of-tolerance stroke (>3%) raises ValueError
        bad = ManualR(cad, raw_increases_toward_retract=True, max_stroke_error_ratio=0.03)
        bad.update(0.0, LIMIT_J505_RETRACT_BIT, 0.0)
        with self.assertRaises(ValueError):
            bad.update(-340.0, LIMIT_J506_EXTEND_BIT, 0.0)

        # Simultaneous limits raises ValueError
        with self.assertRaises(ValueError):
            tracker.update(0.0, LIMIT_J505_RETRACT_BIT | LIMIT_J506_EXTEND_BIT, 0.0)

    def test_replay_live_csv_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "live.csv"
            with p.open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["t_s", "mode", "target", "r_mm", "vel_mm_s", "limits"])
                w.writerow([0.1, 2, 0.0, 0.0, 0.0, 2])
                w.writerow([1.0, 2, -100.0, -187.05, -100.0, 0])
                w.writerow([2.0, 2, 0.0, -374.10, 0.0, 1])
                w.writerow([3.0, 2, 0.0, 0.05, 0.0, 2])
            summary = replay_live_csv(p, limits_json=DEFAULT_LIMITS_JSON)
            self.assertEqual(summary["n_samples"], 4)
            self.assertEqual(summary["n_online_calibrated"], 4)
            self.assertAlmostEqual(summary["measured_stroke_mm"], 374.10, places=2)
            self.assertAlmostEqual(summary["r_model_min_mm"], -66.690, places=2)
            self.assertAlmostEqual(summary["r_model_max_mm"], 306.386, places=2)


if __name__ == "__main__":
    unittest.main()
