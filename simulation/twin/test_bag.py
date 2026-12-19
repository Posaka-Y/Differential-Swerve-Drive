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

    def test_burst(self):
        from collections import defaultdict

        from tools import trace_v3 as tr

        from .bag import bursts, check_block, usb

        index = tr.BurstLegIndex()
        index.starts[1, "back"] = 200000
        index.ticks = [(1, 200000, 65537, (65537,) * 3)]

        def block(t):
            return dict(
                tr.current_block(
                    0,
                    1,
                    tr.BLOCK.pack(t, 1, 65535 if t == 2**32 - 2 else 32767, *range(20)),
                ),
                boot=27,
                epoch=1,
                log=5,
            )

        b = block(2**32 - 2)
        check_block(b)
        with self.assertRaises(ValueError):
            check_block(dict(b, samples=[]))
        conflict = block(8)
        conflict["samples"][0]["command1"] = 123
        rows = {
            "burst": [b, b, block(8), conflict],
            "motor": [{"unit": 1, "ms": 0, "us": 206000}],
        }
        a = {}
        bursts(a, {}, rows, index, lambda x: x / 1e6)
        self.assertFalse(a["burst_valid"][0].any())
        self.assertEqual(a["burst_valid"].sum(), 18)
        self.assertAlmostEqual(a["burst_t"][1, 0, 102], 0.204)
        self.assertAlmostEqual(a["burst_t_error_s"][1, 0, 102], 0.002)
        self.assertTrue(np.isnan(a["burst_current"][1, 0, 105:111]).all())
        errors = defaultdict(int)
        usb([["rx", 1, "xy"], ["rx", 2, "03ff00"]], 0, {"rx": index.rx}, rows, errors)
        self.assertEqual((errors["invalid_chunk"], index.rx.drops), (1, 1))


# Optional CPU-only diagnostic for the DEV4 run. Compile the actual control()
# with a host input adapter, bypassing CAN transport and safety state machines.
ADAPTER = r"""
#include "drive_v3_app.c"
#include <stdio.h>
int main(void) {
    drive_app_t d;
    drive_init(&d,(drive_io_t){0},1,1);
    d.controller.profiled=1;
    drive_v2_trajectory_t *r=&d.active;
    drive_sample_t m={.amt_ok=true,.motors_ok=true,.calibrated=true};
    unsigned age,ms=100;
    while (scanf("%u%d%d%d%d%d%f%hd%hd",&age,&r->steer_mdeg,
        &r->steer_rate_mdeg_s,&r->steer_accel_mdeg_s2,&r->wheel_rpm_milli,
        &r->wheel_accel_rpm_milli_s,&m.steer_deg,&m.rpm1,&m.rpm2)==9) {
        d.committed_ms=ms-age;
        control(&d,ms++,m);
        if (d.errors) return 1;
        printf("%d %d\n",d.output.motor1_current,d.output.motor2_current);
    }
}
"""


def replay_inputs(a, leg, u):
    from .bag import delta

    ms = a["burst_ms"][leg, u]
    origin = int(ms[0])
    # Each block constrains the active command at its first sample. Place
    # intervening transitions midway between the two observed block starts.
    seq = a["burst_applied16"][leg, u, ::5]
    assert np.isfinite(seq).all()
    ix = np.flatnonzero(
        (a["tick_committed"] != 0) & (abs(a["tick_t"] - a["burst_t"][leg, u, 0]) < 1.2)
    )
    ticks = {a["tick_command"][i] % 65536: i for i in ix}
    idx = np.array([ticks[n] for n in seq])
    j = np.arange(len(ms))
    # Nearest block when a command is held, linear sequence between skipped IDs.
    active = np.rint(np.interp(j, j[::5], idx)).astype(int)
    age = j - np.maximum.accumulate(np.where(np.diff(active, prepend=-1) != 0, j, 0))

    def interp(t, x):
        local = delta(t.astype(np.int64), origin)
        return np.interp(j, local, x)

    motor = (a["motor_unit"] == u + 1) & (
        abs(a["motor_t"] - a["burst_t"][leg, u, 0]) < 1.2
    )
    rpm = [
        np.rint(interp(a["motor_ms"][motor], x)) for x in a["motor_rpm_raw"][motor].T
    ]
    full = ix[np.isfinite(a["tick_sample_us"][ix, u])]
    angle = (
        interp(a["tick_sample_us"][full, u] / 1000, a["tick_steer_mdeg"][full, u])
        / 1000
    )
    fields = ("target_mdeg", "rate_mdeg_s", "accel_mdeg_s2", "rpm_milli", "rpm_milli_s")
    return np.column_stack(
        [age, *[a["tick_" + k][active, u] for k in fields], angle, *rpm]
    )


def replay_check(path):
    import io
    import subprocess

    with tempfile.TemporaryDirectory() as tmp, np.load(path) as a:
        exe = tmp + "/replay"
        subprocess.run(
            [
                "cc",
                "-DDSD_DRIVE_CAN_APP",
                "-Ifirmware/canonical",
                "-Ifirmware/include",
                "-Icentral_firmware/include",
                "-ffunction-sections",
                "-Wl,--gc-sections",
                "-x",
                "c",
                "-",
                "firmware/src/config/unit_control_defaults.c",
                "firmware/src/control/unit_controller.c",
                "-lm",
                "-o",
                exe,
            ],
            input=ADAPTER,
            text=True,
            check=True,
        )
        for leg in range(2):
            diffs = []
            for u in range(3):
                inputs = replay_inputs(a, leg, u)
                buf = io.StringIO()
                np.savetxt(buf, inputs, fmt=["%d"] * 6 + ["%.6f", "%d", "%d"])
                result = subprocess.check_output([exe], input=buf.getvalue(), text=True)
                diffs.append(
                    np.loadtxt(io.StringIO(result)) - a["burst_cmd_raw"][leg, u]
                )
            for label, x in [
                ("window", np.array(diffs)),
                ("first400", np.array(diffs)[:, 100:500]),
            ]:
                d = abs(x[np.isfinite(x)])
                print(leg, label, len(d), sum(d == 0), np.percentile(d, [50, 95, 100]))


if __name__ == "__main__":
    import sys

    replay_check(sys.argv[1])
