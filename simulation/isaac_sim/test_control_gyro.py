"""Time-base regression checks for the robust screen. No GPU or hardware required."""

import json
import subprocess
import unittest
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import numpy as np
from control_screen import Screen
from field_lab import gyro_diagnostics
from field_review import control_report, evidence
from lab_translation_odometry import COUNTS_PER_RAD, TranslationOdometry
from night_plan import validate_plan
from odom_roller_contact import JOINTS

HERE = Path(__file__).resolve().parent
FIRMWARE = HERE.parents[1] / "firmware"


class GyroFeedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.library = Path(work.name) / "test_f405.so"
        subprocess.run([
            "cc", "-shared", "-fPIC", "-std=c11", "-I", str(FIRMWARE / "include"),
            str(HERE / "f405_yaw_sil.c"), str(FIRMWARE / "src/odom_gyro.c"),
            str(FIRMWARE / "src/odometry.c"), "-lm", "-o", str(cls.library),
        ], check=True)

    def integrate(self, **options):
        with ExitStack() as stack:
            view = SimpleNamespace(shared_metatype=SimpleNamespace(dof_names=JOINTS))
            odom = TranslationOdometry(self.library, view, [1, 0], stack, **options)
            samples = []
            for tick in range(41):
                # A brief pulse entirely between two 50 Hz samples and an independent reverse run.
                rates = np.array([2.0 if 4 <= tick < 14 else 0.0, 0.0])
                counts = np.array([[0, 0, 0], [0, tick, -tick]])
                odom.update(counts / COUNTS_PER_RAD, rates)
                self.assertFalse(odom.fault.any())
                samples.append(odom.pose.copy())
            return np.array(samples)

    def test_causal_1khz_integration_keeps_legacy_hold_and_lane_order(self):
        legacy = self.integrate()
        np.testing.assert_array_equal(legacy, self.integrate(gyro_hz=50))
        np.testing.assert_array_equal(legacy[:, 1, 2], 0)
        fresh = self.integrate(gyro_hz=1000)
        np.testing.assert_array_equal(fresh[:, 0], legacy[:, 0])
        self.assertLess(fresh[-1, 0, 0], 0)
        self.assertEqual(fresh[4, 1, 2], 0)
        self.assertAlmostEqual(fresh[5, 1, 2], 0.002)
        self.assertAlmostEqual(fresh[-1, 1, 2], 0.02)
        self.assertAlmostEqual(fresh[-1, 1, 1], -200 * np.sin(0.02), places=4)

    def test_record_only_window_uses_mean_capture_time_and_excludes_partial_tail(self):
        data = np.arange(49, dtype=float)
        diagnostics = gyro_diagnostics(np.stack([data, -data]))
        np.testing.assert_array_equal(diagnostics["gyro_mean_capture_us"], [10500, 30500])
        np.testing.assert_array_equal(diagnostics["gyro_z_mean_rad_s"], [[10.5, 30.5], [-10.5, -30.5]])
        self.assertEqual(gyro_diagnostics(data[None, :10])["gyro_z_mean_rad_s"].shape, (1, 0))

    def test_unsupported_or_unrequested_rates(self):
        plan = {"task_id": "curve_tracking", "search_engine": "robust"}
        for bad in (0, True, 100, "1000", 1000.0, None):
            with self.assertRaises(ValueError):
                validate_plan(plan | {"gyro_hz": bad})
            with self.assertRaises(ValueError):
                self.integrate(gyro_hz=bad)
        for hz in (50, 1000):
            self.assertEqual(validate_plan(plan | {"gyro_hz": hz})["gyro_hz"], hz)
        with self.assertRaises(ValueError):
            validate_plan({"gyro_hz": 1000})

    def test_restart_cannot_relabel_old_results(self):
        now = datetime.now(UTC)
        mission = {"started_at": now.isoformat(), "deadline": (now + timedelta(hours=1)).isoformat(), "seed": 1}
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            s = Screen(folder, mission)
            self.assertEqual(s.state["gyro_hz"], 50)
            s.publish("search")
            before = s.summary.read_bytes()
            with self.assertRaisesRegex(ValueError, "gyro_hz"):
                Screen(folder, mission | {"gyro_hz": 1000})
            self.assertEqual(s.summary.read_bytes(), before)
            control_report(folder, json.loads(before), [], [], False)
            self.assertIn("50 Hz", (folder / "evidence.md").read_text())
            self.assertEqual(evidence(s.state)["gyro_hz"], 50)


if __name__ == "__main__":
    unittest.main()
