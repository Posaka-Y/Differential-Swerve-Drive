import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from mcap_ros2.writer import Writer

from .bag import convert, correlation, drift, timing


class TestBag(unittest.TestCase):
    def test_drift_and_lag(self):
        t = np.arange(600) * 0.01
        self.assertAlmostEqual(drift(t, 2 + 37e-6 * t)["drift_ppm"], 37, delta=1)
        v = np.random.default_rng(4).normal(size=t.size)
        mid = (t[1:] + t[:-1]) / 2
        self.assertEqual(correlation(t, v, mid + 0.04, np.diff(v))["lag_ms"], 40)
        self.assertIsNone(correlation(t, v, mid, np.zeros_like(mid)))

    def test_order(self):
        q = timing(np.array([0, 1, 1, 3, 2, 9]))
        self.assertEqual(
            (q["duplicates"], q["reversals"], q["gaps_s"]), (1, 1, [[3, 9]])
        )

    def test_sim(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bag.mcap"
            with Writer(str(path)) as w:
                clock = w.register_msgdef(
                    "rosgraph_msgs/msg/Clock",
                    "builtin_interfaces/Time clock\n"
                    + "=" * 80
                    + "\nMSG: builtin_interfaces/Time\nint32 sec\nuint32 nanosec",
                )
                string = w.register_msgdef("std_msgs/msg/String", "string data")
                joint = w.register_msgdef(
                    "sensor_msgs/msg/JointState",
                    "std_msgs/Header header\nstring[] name\nfloat64[] position\nfloat64[] velocity\n"
                    + "=" * 80
                    + "\nMSG: std_msgs/Header\nbuiltin_interfaces/Time stamp\n"
                    + "=" * 80
                    + "\nMSG: builtin_interfaces/Time\nint32 sec\nuint32 nanosec",
                )
                for i in range(2):
                    log = 10**18 + 10**9 * i
                    w.write_message(
                        "/dsd_sim/clock",
                        clock,
                        {"clock": {"sec": 2, "nanosec": i * 10000000}},
                        log_time=log,
                    )
                    w.write_message(
                        "/dsd_sim/joint_states",
                        joint,
                        {
                            "header": {"stamp": {"sec": 0, "nanosec": 0}},
                            "name": [
                                f"{k}_link_{j}"
                                for k in ("wheel", "steering")
                                for j in (3, 1, 2)
                            ],
                            "position": [0, 0, 0, 3, 1, 2],
                            "velocity": [30, 10, 20, 0, 0, 0],
                        },
                        log_time=log + 1,
                    )
                    w.write_message(
                        "/dsd_sim/trial/sample",
                        string,
                        {"data": json.dumps({"vx": 0.1, "phase": "out"})},
                        log_time=log + 1,
                    )
            m = convert(path, path.parent)
            self.assertEqual(m["source"], "sim")
            self.assertIn("current", m["unavailable"])
            with np.load(path.parent / "run.npz") as a:
                np.testing.assert_allclose(a["cmd_t"], [0, 0.01])
                self.assertEqual(a["cmd_log_ns"][0], 10**18 + 1)
                self.assertEqual(a["current"].shape, (2, 3, 2))
                np.testing.assert_allclose(a["drive_t"], [0, 0.01])
                np.testing.assert_allclose(a["wheel_rad_s"][0], [10, 20, 30])
                np.testing.assert_allclose(a["steer_rad"][0], [1, 2, 3])

    def test_real(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bag.mcap"
            with Writer(str(path)) as w:
                schema = w.register_msgdef(
                    "dsd_msgs/msg/DriveState",
                    "std_msgs/Header header\nuint64 central_time_us\nfloat32[3] steer_rad\nfloat32[3] wheel_rad_s\nfloat32[3] motor_current_a\n"
                    + "=" * 80
                    + "\nMSG: std_msgs/Header\nbuiltin_interfaces/Time stamp\n"
                    + "=" * 80
                    + "\nMSG: builtin_interfaces/Time\nint32 sec\nuint32 nanosec",
                )
                string = w.register_msgdef("std_msgs/msg/String", "string data")
                for i in range(10):
                    log = 10**9 + i * 20000000 + (300000000 if i >= 5 else 0)
                    w.write_message(
                        "/trial/sample",
                        string,
                        {
                            "data": json.dumps(
                                {"phase": "out", "vx": 0.1, "mask": 1, "boot": 24}
                            )
                        },
                        log_time=log,
                    )
                    w.write_message(
                        "/state/drive",
                        schema,
                        {
                            "header": {"stamp": {"sec": 1, "nanosec": i * 20001000}},
                            "central_time_us": i * 20000,
                            "steer_rad": [0] * 3,
                            "wheel_rad_s": [1, -1, -1],
                            "motor_current_a": [0] * 3,
                        },
                        log_time=log + 1000000,
                    )
                    w.write_message(
                        "/camera/image_raw/compressed",
                        string,
                        {"data": "ignored"},
                        log_time=log + 2000000,
                    )
            m = convert(path.parent, path.parent)
            self.assertTrue(m["aggregate_current_all_zero"])
            self.assertTrue(m["legs"]["out"]["sign_match"])
            self.assertEqual(m["quality"]["drive"]["gaps_s"], [])
            self.assertEqual(m["late_samples_in_receipt_gaps"][0]["drive"], 5)
            self.assertAlmostEqual(m["time_sync"]["drift_ppm"], 50)
            with np.load(path.parent / "run.npz") as a:
                self.assertTrue(np.isnan(a["current"]).all())
                self.assertTrue(np.isnan(a["cmd_twist"][:, 1:]).all())
