import csv
import json
import tempfile
import unittest
from pathlib import Path

from tools.trial_diagnostics.motors import CLOCK, analyze_motor


class MotorDiagnostics(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "motor_2.csv"
        self.rows = [
            {
                "drive_ms": t % CLOCK,
                "fresh1": 1,
                "fresh2": 1,
                "cmd1": -123,
                "cmd2": 234,
                "cmd_enqueued": 1,
                "feedback1": -142,
                "feedback2": 92,
                "rpm1": 0,
                "rpm2": -100,
                "angle1": 8191,
                "angle2": round(600 - 100 * 0.006 * 8192 / 360 * t) % 8192,
            }
            for t in range(-150, 151)
        ]
        for t, rpm, angle in [(-1, -5, 8191), (0, -254, 0), (1, 2, 1)]:
            self.rows[t + 150].update(rpm1=rpm, angle1=angle)

    def result(self, center=0):
        with self.path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=self.rows[0])
            writer.writeheader()
            writer.writerows(self.rows)
        result = analyze_motor(self.path, center)
        json.dumps(result, allow_nan=False)
        return result

    def test_spike_and_motion_cross_clock_and_encoder_wrap(self):
        r = self.result()
        self.assertEqual(r["unit"], 2)
        self.assertEqual(r["window"]["missing_ticks"], 0)
        s = r["motors"]["M1"]
        self.assertEqual(s["inference"]["kind"], "isolated_rpm_spike")
        self.assertTrue(s["observed"]["spike"]["mixed_bytes_match"])
        self.assertEqual(s["observed"]["spike"]["angle_delta_counts"], 2)
        m = r["motors"]["M2"]
        self.assertEqual(m["inference"]["kind"], "rotation_supported")
        self.assertAlmostEqual(
            m["observed"]["motion"]["angle_delta_deg"], -180, delta=0.05
        )
        self.assertEqual(m["observed"]["motion"]["rpm_integral_deg"], -180)

    def test_missing_or_held_measurement(self):
        self.rows[150].update(fresh1=0, feedback1=32123)
        r = self.result()
        s = r["motors"]["M1"]
        self.assertEqual(s["inference"]["kind"], "insufficient_data")
        self.assertEqual(s["observed"]["peak_abs_feedback_raw"], 142)
        self.assertIsNone(s["observed"]["spike"])
        self.assertEqual(r["motors"]["M2"]["inference"]["kind"], "rotation_supported")
        del self.rows[149]
        self.assertEqual(
            self.result()["motors"]["M2"]["inference"]["kind"], "insufficient_data"
        )

    def test_no_spike_across_gap(self):
        del self.rows[149]
        r = self.result()
        self.assertEqual(r["window"]["missing_ticks"], 1)
        self.assertIsNone(r["motors"]["M1"]["observed"]["spike"])
        self.assertEqual(r["motors"]["M1"]["inference"]["kind"], "insufficient_data")

    def test_unrelated_spike_and_missing_center(self):
        s = self.result(99)["motors"]["M1"]
        self.assertEqual(s["observed"]["window_spike_count"], 1)
        self.assertIsNone(s["observed"]["spike"])
        self.assertEqual(s["inference"]["kind"], "inconclusive")
        self.assertEqual(
            self.result(5000)["motors"]["M1"]["inference"]["kind"], "insufficient_data"
        )

    def test_angle_disagreement(self):
        for r in self.rows:
            r.update(angle2=500)
        self.rows[151]["angle1"] = 78
        for s in self.result()["motors"].values():
            self.assertEqual(s["inference"]["kind"], "inconclusive")

    def test_duplicate(self):
        self.rows.insert(150, self.rows[150])
        with self.assertRaises(ValueError):
            self.result()
