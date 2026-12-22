import contextlib
import csv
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

    def test_v3_telemetry(self):
        v3_bag(self.bag)
        self.cli("digest", self.bag, "--out", self.root)
        digest = json.loads((self.root / "digest.json").read_text())
        self.assertEqual(digest["topics"]["/sysid/telemetry"], [240, 50])
        low, high = digest["allocation"]["current_cmd_a"]
        self.assertLess(low, 0)
        self.assertGreater(high, 0)
        self.cli("export-sysid", self.bag, "--out", self.root)
        with (self.root / "drive_sysid.csv").open() as f:
            row = next(csv.DictReader(f))
        self.assertEqual(
            [
                float(row[k])
                for k in (
                    "current_a_cmd_a",
                    "current_b_cmd_a",
                    "current_cmd_a",
                    "motor_current_a",
                )
            ],
            [1, -1, 1, 2],
        )
        with (self.root / "odom_sysid.csv").open() as f:
            row = next(csv.DictReader(f))
        self.assertEqual(
            [float(row[k]) for k in ("j4_m_s", "j5_m_s", "j6_m_s", "imu_gyro_rad_s")],
            [0.3 / 1.1, 0.5, 0.5, 0.03],
        )

    def test_steer_wrap_and_sensor_fallback(self):
        path = self.root / "wrap.jsonl"
        with path.open("w") as f:
            for i, angle in enumerate((179, -179, -178)):
                t = i * 0.02
                data = {
                    "t_central_us": i * 20000,
                    "steer_rad": [math.radians(angle)] * 3,
                    "wheel_rad_s": [32 / 11] * 3,
                    "j4_m_s": -1 if i == 0 else None,
                    "gyro_rad_s": 1 if i == 0 else None,
                }
                print(
                    json.dumps({"topic": "/sysid/telemetry", "t": t, "data": data}),
                    file=f,
                )
            print(
                json.dumps(
                    {"topic": "/imu/data_raw", "t": 0.02, "data": {"gyro_rad_s": -2}}
                ),
                file=f,
            )
        self.cli("export-sysid", path, "--out", self.root, "--dt", 0.02)
        with (self.root / "drive_sysid.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["motor_a_rad_s"], "")
        steer = math.radians(2) / 0.02 / (8 / 11)
        self.assertAlmostEqual(float(rows[3]["motor_a_rad_s"]), steer + 1)
        self.assertAlmostEqual(float(rows[3]["motor_b_rad_s"]), steer - 1)
        with (self.root / "odom_sysid.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(rows[1]["j4_m_s"], "")
        self.assertEqual(float(rows[1]["imu_gyro_rad_s"]), -2)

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


def v3_bag(path, telemetry=None, n=240, status=None):
    """50 Hz V3 CDR stream. Optionally use the real bridge to serialize telemetry."""
    magic = b"\x89MCAP0\r\n"
    channels = [
        ("/sysid/telemetry", "std_msgs/msg/String"),
        ("/odom", "nav_msgs/msg/Odometry"),
        ("/localization/pose", "geometry_msgs/msg/PoseWithCovarianceStamped"),
        ("/state/drive", "dsd_msgs/msg/DriveState"),
    ]
    if status:
        channels.append(("/trial/status", "std_msgs/msg/String"))
    dt = 0.02
    x = y = yaw = w = 0.0
    with path.open("wb") as f:
        f.write(magic + record(1, string(b"ros2") + string(b"test")))
        for cid, (topic, name) in enumerate(channels, 1):
            f.write(
                record(
                    3,
                    pack("H", cid) + string(name.encode()) + string(b"") + string(b""),
                )
            )
            f.write(
                record(
                    4,
                    pack("HH", cid, cid)
                    + string(topic.encode())
                    + string(b"cdr")
                    + string(b""),
                )
            )
        for i in range(n):
            us = i * 20000
            t = us * 1000
            header = pack("iI", t // 10**9, t % 10**9) + string(b"map\0")
            rate = math.sin(i * 0.03)
            speeds = [(0.3 + 0.2 * rate) / 1.1, 0.5 + 0.08 * rate, 0.5 - 0.08 * rate]
            gyro = rate / 1.2 + 0.03
            ma = round(2000 * math.sin(0.07 * i) + 1000 * math.cos(0.113 * i))
            u = ma * 0.001
            if telemetry:
                message = telemetry(us, speeds, gyro, w, ma)
            else:
                message = json.dumps(
                    {
                        "t_central_us": us,
                        "steer_rad": [0] * 3,
                        "wheel_rad_s": [w] * 3,
                        "current_a_cmd_a": [u] * 3,
                        "current_b_cmd_a": [-u] * 3,
                        "current_cmd_a": [u] * 3,
                        "j4_m_s": speeds[0],
                        "j5_m_s": speeds[1],
                        "j6_m_s": speeds[2],
                        "gyro_rad_s": gyro,
                    }
                )
            pose = pack(
                "7d", x, y, 0, 0, 0, math.sin(yaw / 2), math.cos(yaw / 2)
            ) + bytes(36 * 8)
            if status:
                payload = string(json.dumps(status(i)).encode() + b"\0")
                f.write(record(5, pack("HIQQ", 5, i, t, t) + b"\0\1\0\0" + payload))
            for cid, payload in enumerate(
                [
                    string(message.encode() + b"\0"),
                    header + string(b"abc\0") + pose + bytes(42 * 8),
                    header + pose,
                    header
                    + pack(
                        "Q9f12B", us, *([0] * 3 + [w] * 3 + [2 * abs(u)] * 3 + [0] * 12)
                    ),
                ],
                1,
            ):
                f.write(record(5, pack("HIQQ", cid, i, t, t) + b"\0\1\0\0" + payload))
            mid = yaw + rate * dt / 2
            x += dt * (0.5 * math.cos(mid) - 0.3 * math.sin(mid))
            y += dt * (0.5 * math.sin(mid) + 0.3 * math.cos(mid))
            yaw += rate * dt
            w += dt * (u - 0.05 * w) / 0.025
        f.write(record(15, pack("I", 0)) + record(2, pack("QQI", 0, 0, 0)) + magic)
