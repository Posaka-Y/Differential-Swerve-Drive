import contextlib
import io
import json
import math
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from .__main__ import main
from .digest import write


def pack(fmt, *v):
    return struct.pack("<" + fmt, *v)


def string(b):
    return pack("I", len(b)) + b


def record(op, b):
    return pack("BQ", op, len(b)) + b


def synthetic(path, n=600):
    magic = b"\x89MCAP0\r\n"
    with path.open("wb") as f:
        f.write(magic + record(1, string(b"ros2") + string(b"test")))
        for i, (name, schema) in enumerate(
            [
                (b"std_msgs/msg/String", b"string data"),
                (
                    b"dsd_msgs/msg/PowerState",
                    b"std_msgs/Header header\nuint64 central_time_us\nfloat32 battery_v\nfloat32 battery_a\nfloat32 aux_v\nfloat32 aux_a\nuint32 usb_drops\nuint32 can_drops",
                ),
            ],
            1,
        ):
            f.write(
                record(
                    3, pack("H", i) + string(name) + string(b"ros2msg") + string(schema)
                )
            )
        for cid, key in enumerate(
            [
                "/state/drive",
                "/state/power",
                "/imu/data_raw",
                "/localization/pose",
                "/odom",
                "/central/state",
            ],
            1,
        ):
            f.write(
                record(
                    4,
                    pack("HH", cid, 2 if cid == 2 else 1)
                    + string(key.encode())
                    + string(b"cdr")
                    + string(b""),
                )
            )
        x = y = yaw = w = 0
        dt = 0.005
        for i in range(n):

            def send(cid, d, i=i):
                b = (
                    d
                    if isinstance(d, bytes)
                    else string(json.dumps(d).encode() + b"\0")
                )
                t = 1700000000000000000 + i * 5000000
                f.write(record(5, pack("HIQQ", cid, i, t, t) + b"\0\1\0\0" + b))

            u = 2 * math.sin(0.07 * i) + math.cos(0.113 * i)
            send(
                1,
                {
                    "wheel_rad_s": [w] * 3,
                    "current_cmd_a": [u] * 3,
                    "motor_a_rad_s": [w] * 3,
                    "motor_b_rad_s": [-w] * 3,
                    "current_a_cmd_a": [u] * 3,
                    "current_b_cmd_a": [-u] * 3,
                    "can_tec": [1, 2, 3],
                },
            )
            w += dt * (u - 0.05 * w - 0.2 * math.tanh(w)) / 0.025
            send(
                2,
                pack("ii", 0, 0)
                + string(b"abc\0")
                + pack("QffffII", 5000 * i, 24, -2, 5, 1, 0, 5 + int(i > 20)),
            )
            rate = math.sin(i * 0.03)
            send(3, {"gyro_rad_s": rate / 1.2 + 0.03})
            pose = {"x_m": x, "y_m": y, "yaw_rad": yaw}
            send(4, pose)
            send(
                5,
                dict(
                    **pose,
                    j4_m_s=(0.3 + 0.2 * rate) / 1.1 + int(i == 500),
                    j5_m_s=0.5 + 0.08 * rate,
                    j6_m_s=0.5 - 0.08 * rate,
                ),
            )
            mid = yaw + rate * dt / 2
            x += dt * (0.5 * math.cos(mid) - 0.3 * math.sin(mid))
            y += dt * (0.5 * math.sin(mid) + 0.3 * math.cos(mid))
            yaw += rate * dt
            send(
                6,
                {
                    "fault_count": 4 + int(i >= 25),
                    "fault_reason": 2 if i >= 25 else 0,
                    "fw": "test",
                },
            )
        f.write(record(15, pack("I", 0)) + record(2, pack("QQI", 0, 0, 0)) + magic)


class Bag(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bag = self.root / "sample.mcap"
        synthetic(self.bag, 50)

    def cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(list(map(str, args))), 0)
        return out.getvalue()

    @patch.dict(os.environ, BAGPACK_READER="pure")
    def test_digest(self):
        self.cli("digest", self.root)
        d = json.loads((self.root / "digest.json").read_text())
        self.assertEqual(d["messages"], 300)
        self.assertEqual(d["power"]["peak_a"], 2)
        self.assertEqual(
            d["counters"]["/state/power:can_drops:1"], {"history": 5, "new": 1}
        )
        self.assertEqual(
            d["counters"]["/central/state:fault_count:1"], {"history": 4, "new": 1}
        )
        self.assertEqual(d["first_fault"][0], 0.125)
        self.assertEqual(d["topics"]["/state/drive"], [50, 200])
        self.assertIn("B-A", self.cli("compare", self.root / "digest.json", self.bag))
        self.assertIn("300", self.cli("index", self.root))

    def test_window(self):
        a = json.loads(
            self.cli(
                "window",
                self.bag,
                "--t0",
                0.01,
                "--t1",
                0.02,
                "--channels",
                "/state/drive",
                "--max-rows",
                2,
                "--format",
                "json",
            )
        )
        self.assertEqual([x["t"] for x in a], [0.01, 0.015])

    def test_bounds(self):
        p = self.root / "long.jsonl"
        p.write_text(
            "".join(
                json.dumps(
                    {
                        "t": i,
                        "topic": "/日本語" * 50 + str(i),
                        "data": {"fault_count": i, "fault_reason": i},
                    }
                )
                + "\n"
                for i in range(150)
            )
        )
        self.assertTrue(write(p, self.root)["truncated"])
        for suffix, size in [("md", 4096), ("json", 6144)]:
            self.assertLessEqual(
                (self.root / ("digest." + suffix)).stat().st_size, size
            )

    def test_runlog(self):
        from tools.runlog.__main__ import main as run

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run(["summary", str(self.root)]), 0)
            self.assertEqual(run([str(self.bag)]), 0)
        self.assertTrue((self.root / "digest.md").exists())

    def test_cdr(self):
        from .mcap_reader import decode

        header = b"\x00\x01\x00\x00" + pack("ii", 1, 2) + string(b"abc\x00")
        drive = decode(
            "dsd_msgs/msg/DriveState",
            header + pack("Q9f12B", 500, *range(9), *range(12)),
            "cdr",
        )
        self.assertEqual(drive["wheel_rad_s"], [3, 4, 5])
        self.assertEqual(drive["can_tec"], [6, 7, 8])
        imu = decode("sensor_msgs/msg/Imu", header + pack("37d", *range(37)), "cdr")
        self.assertEqual(imu["gyro_rad_s"], 15)
        odom = decode(
            "nav_msgs/msg/Odometry",
            header + string(b"abc\x00") + pack("85d", *range(85)),
            "cdr",
        )
        self.assertEqual(odom["vx_m_s"], 43)

    def test_hold_and_reboot(self):
        path = self.root / "history.jsonl"
        with path.open("w") as f:
            for i, w in enumerate([0, 0.2, 0.3, 0, 0.4]):
                d = {
                    "wheel_rad_s": [w] * 3,
                    "cmd_rad_s": [0] * 3,
                    "central_boot_id": int(i >= 3),
                    "fault_count": [5, 6, 6, 2, 2][i],
                }
                print(json.dumps({"topic": "/state/drive", "t": i, "data": d}), file=f)
        result = write(path, self.root)
        self.assertEqual(
            result["counters"]["/state/drive:fault_count:1"], {"history": 7, "new": 1}
        )
        self.assertEqual(result["drive"]["1"]["rerotations"], 2)
