"""No USB, motors or camera. Run with the repository's Jazzy test environment."""

import importlib.util
import json
import math
import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import rclpy
from dsd_ros2 import roundtrip_node as rt
from dsd_ros2 import trial_recorder_node as rec
from rclpy.serialization import serialize_message
from sensor_msgs.msg import LaserScan
from std_msgs.msg import String

from tools.dev_drive import Calibration, Session
from tools.link import dsd_link as link


class TestTrial(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.pad = (False, False, False, (0, 0, 0))
        self.rows, self.sent = [], []
        self.s = s = Session(rt.SPEED, Calibration(emit=lambda e: None))
        s.boot, s.state, s.peer_mask = 3, (2, 0, 1, 0), 15
        s.status = [0] * 25
        s.imu_odom_raw = [0] * 13 + [5]
        s.calibration.phase = "MANUAL"
        s.calibration.ack_mask = 1
        self.n = n = SimpleNamespace(
            session=s,
            run_id="fake",
            started=90.0,
            phase="ready",
            stopping=None,
            first_stop=None,
            control_missing=[],
            health_at=-math.inf,
            recorded_at=-math.inf,
            cross_at=-math.inf,
            error=None,
            pad=object(),
            valid=True,
            sync=SimpleNamespace(samples=[1]),
            pressed=True,
            start_boot=3,
            cycle=None,
            expected_mask=1,
            previous_options=False,
            r1_up=False,
            decoder=link.Decoder(),
            get_logger=lambda: Mock(),
            report=SimpleNamespace(publish=lambda msg: self.rows.append(json.loads(msg.data))),
            send=lambda kind, data: self.sent.append((kind, data)),
            send_mode=lambda action: self.sent.append((link.MODE_REQ, action)),
        )
        for name in ("stop", "transition", "off_confirmed"):
            setattr(n, name, getattr(rt.RoundTripBridge, name).__get__(n))
        self.x = self.v = 0.0

    def step(self, hold=True, ok=True, ages=None):
        self.now += 0.02
        s, n = self.s, self.n
        if ok:
            n.recorded_at = self.now
        s.last_rx = s.imu_at = s.drive_at = int((self.now - n.started) * 1000)
        for name, age in (ages or {}).items():
            setattr(s, name, getattr(s, name) - age)
        s.status[0] = int(self.now * 1e6)
        s.odometry = [s.status[0], self.x, 0.0, 0.0, self.v, 0.0, 0.0]
        reading = (False, hold, False, (0.0, 0.0, 0.0))
        with (
            patch.object(rt, "controls", return_value=reading),
            patch.object(rt, "time", SimpleNamespace(monotonic=lambda: self.now)),
        ):
            rt.RoundTripBridge.tick(n)
        if self.sent and self.sent[-1][0] == link.TELEOP_INPUT:
            cmd = link.LAYOUT[link.TELEOP_INPUT].unpack(self.sent[-1][1])[3]
            self.x += self.v * 0.02
            self.v += (cmd - self.v) * 0.02 / 0.15

    def recorder(self):
        return SimpleNamespace(
            execute=True, finished=False, folder=Path("fake"), latest={}, crosses=[],
            open_gaps={}, comparison_gaps=[], last_status=None, get_logger=Mock(),
            ready=SimpleNamespace(publish=lambda msg: rt.RoundTripBridge.health(self.n, msg)),
        )

    def notify(self, writer, lost=None):
        for topic in rec.CONTROL + rec.COMPARISON:
            if topic != lost:
                writer.latest[topic] = self.now
        with patch.object(rec.time, "monotonic", return_value=self.now):
            rec.TrialRecorder.health(writer)

    def test_comparison_outage_and_recovery(self):
        for topic in rec.COMPARISON:
            with self.subTest(topic=topic):
                self.setUp()
                w = self.recorder()
                self.step(False)
                for i in range(350):
                    if i % 5 == 0:
                        self.notify(w, topic if i >= 200 else None)
                    self.step(ok=False)
                self.assertFalse(self.n.error)
                self.assertGreater(self.x, 0)
                self.assertEqual(len(w.comparison_gaps), 1)
                gap = w.comparison_gaps[0]
                self.assertEqual(gap["topic"], topic)
                self.assertIsNone(gap["recovered_at"])
                self.notify(w)
                self.assertGreater(gap["recovered_at"], gap["detected_at"])
                self.assertFalse(self.n.stopping)

    def test_control_loss_stops_and_preserves_first_reason(self):
        for topic in rec.CONTROL:
            with self.subTest(topic=topic):
                self.setUp()
                w = self.recorder()
                self.step(False)
                self.notify(w)
                for i in range(65):
                    if i % 5 == 0:
                        self.notify(w, topic)
                    self.step(ok=False)
                self.assertIn(topic, self.n.error)
                self.assertEqual(self.sent[-1], (link.MODE_REQ, link.STOP))
                first = self.rows[-1]["first_stop"].copy()
                self.notify(w)
                self.now += 2.1
                self.step()
                self.assertEqual(self.n.phase, "aborted")
                self.assertEqual(first, self.rows[-1]["first_stop"])
                self.assertIn(topic, first["cause"])
                self.assertIn("未確認", self.n.error)
                self.assertEqual(self.sent[-1], (link.MODE_REQ, link.STOP))

    def test_prestart_and_legacy_health(self):
        w = self.recorder()
        self.n.pressed = False
        w.crosses = [(self.now, True)] * 20
        for topic in rec.COMPARISON:
            w.latest.clear()
            self.notify(w, topic)
            self.assertEqual(self.n.recorded_at, -math.inf)
            self.assertEqual(self.n.cross_at, -math.inf)
            self.now += 0.1
        self.notify(w)
        self.assertEqual(self.n.cross_at, self.now)
        self.n.pressed = True
        good = self.now
        for run_id, ok, mono in [("other", True, good+1), ("fake", False, good+1),
                                 ("fake", True, good+0.5), ("fake", True, good+3)]:
            msg = String(data=json.dumps(dict(run_id=run_id, ok=ok, mono=mono, cross=True)))
            with patch.object(rt.time, "monotonic", return_value=good+2):
                rt.RoundTripBridge.health(self.n, msg)
        self.assertEqual(self.n.recorded_at, good)
        self.assertEqual(self.n.health_at, good+1)

    def test_direct_feedback_during_scan_gap(self):
        for field, label in (("last_rx", "central"), ("drive_at", "drive"), ("imu_at", "IMU")):
            with self.subTest(field=field):
                self.setUp()
                self.step(False)
                w = self.recorder()
                self.notify(w, "/scan")
                self.step(ok=False, ages={field: 99})
                self.assertIsNone(self.n.error)
                self.step(ok=False, ages={field: 100})
                self.assertIn(label + " feedback stale", self.n.first_stop["cause"])
                self.assertEqual(self.sent[-1], (link.MODE_REQ, link.STOP))

    def test_recording_heartbeat_stops_with_fresh_feedback(self):
        self.step(False)
        self.notify(self.recorder())
        for _ in range(32):
            self.step(ok=False)
        self.assertEqual(self.n.first_stop["cause"], "recorder heartbeat lost")
        self.assertEqual(self.sent[-1], (link.MODE_REQ, link.STOP))

    def test_result_keeps_gap_and_original_stop(self):
        w = self.recorder()
        self.notify(w)
        self.now += 0.5
        self.notify(w, rec.CROSS)
        self.step(False)
        self.step()
        self.step(False)
        self.s.state = (0, 1, 0, 0)
        self.step(False)
        with TemporaryDirectory() as tmp:
            w.folder = Path(tmp)
            w.files = [Mock()]
            w.context = Mock()
            w.create_timer = Mock()
            rec.TrialRecorder.sample(w, self.rows[-1])
            result = json.loads((w.folder / "result.json").read_text())
            self.assertEqual(result["first_stop"]["cause"], "R1 released")
            self.assertEqual(result["comparison_gaps"][0]["topic"], rec.CROSS)
            self.assertIsNone(result["comparison_gaps"][0]["recovered_at"])
            self.assertFalse(result["completed"])
            self.assertTrue(result["off"])

    def test_complete_requires_post_stop_off(self):
        self.step(False)
        for i in range(1600):
            self.step()
            self.assertLessEqual(abs(self.v), rt.SPEED + 1e-6)
            if self.n.stopping:
                break
        self.assertEqual(self.n.phase, "stopping")
        self.assertEqual(list(self.n.cycle.windows), ["start", "turn", "home"])
        self.assertAlmostEqual(self.x, 0.0, delta=0.003)
        self.assertEqual(self.sent[-1], (link.MODE_REQ, link.STOP))
        self.s.state = (0, 1, 0, 0)
        self.step(False)
        self.assertEqual(self.n.phase, "complete")
        self.assertTrue(self.rows[-1]["off"])
        self.assertEqual(list(self.rows[-1]["leg_stops"]), ["out", "back"])

    def test_loss_and_deadman(self):
        for cause in ("r1", "bag", "boot", "mask"):
            self.setUp()
            self.step(False)
            self.step()
            if cause == "boot":
                self.s.boot += 1
            if cause == "mask":
                self.s.calibration.ack_mask = 0
            for i in range(33):
                self.step(cause != "r1", cause != "bag")
            self.assertIsNotNone(self.n.error)
            self.assertEqual(self.sent[-1], (link.MODE_REQ, link.STOP))
            self.s.state = (0, 1, 0, 0)
            self.step(False)
            self.assertEqual(self.n.phase, "aborted")


class TestIO(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault("ROS_DOMAIN_ID", "176")
        rclpy.init()
        self.addCleanup(rclpy.try_shutdown)

    def test_bridge_only_one_writer(self):
        import sys

        with os.fdopen(os.open("/dev/null", os.O_RDONLY), "rb") as fd:
            serial = Mock()
            port = serial.Serial.return_value
            port.write.side_effect = len
            port.fileno.return_value = fd.fileno()
            with (
                patch.dict(sys.modules, serial=serial),
                patch.object(rt, "find_dualsense", return_value=Mock()),
                patch.object(rt.RoundTripBridge, "synchronize"),
            ):
                original = rt.RoundTripBridge.declare_parameter

                def parameter(obj, key, value=None, *a, **kw):
                    return original(obj, key, "fake" if key == "run_id" else value, *a, **kw)

                with patch.object(rt.RoundTripBridge, "declare_parameter", parameter):
                    node = rt.RoundTripBridge()
                try:
                    self.assertEqual(node.ob_mode, "roundtrip")
                    self.assertEqual(serial.Serial.call_count, 1)
                    self.assertFalse(any(t.topic_name.startswith("/cmd/") for t in node.subscriptions))
                    hello = link.decode(port.write.call_args_list[0].args[0])
                    self.assertEqual(link.LAYOUT[link.HELLO].unpack(hello.payload)[1], link.DEV_HOST)
                    with self.assertRaises(ValueError):
                        node.send_mode(link.ARM)
                finally:
                    node.destroy_node()

    def test_recording_health_over_dds(self):
        with TemporaryDirectory() as tmp:
            node = rec.TrialRecorder(parameter_overrides=[
                rt.Parameter("folder", value=str(Path(tmp) / "fake")),
                rt.Parameter("execute", value=True),
            ])
            try:
                listener = rclpy.create_node("test_roundtrip_health")
                try:
                    n = SimpleNamespace(run_id="fake", pressed=False, health_at=-math.inf,
                                        recorded_at=-math.inf, cross_at=-math.inf)
                    listener.create_subscription(
                        String, "/trial/recording", lambda msg: rt.RoundTripBridge.health(n, msg),
                        rt.qos.QOS_STATE,
                    )

                    def deliver(lost):
                        start = time.monotonic()
                        while n.health_at < start and time.monotonic() < start + 2:
                            node.latest = {k: time.monotonic() for k in rec.CONTROL + rec.COMPARISON
                                           if k != lost}
                            node.health()
                            rclpy.spin_once(listener, timeout_sec=0.05)
                        self.assertGreaterEqual(n.health_at, start)

                    deliver("/scan")
                    self.assertEqual(n.recorded_at, -math.inf)
                    n.pressed = True
                    deliver("/scan")
                    self.assertEqual(n.recorded_at, n.health_at)
                    deliver("/odom")
                    self.assertLess(n.recorded_at, n.health_at)
                    self.assertEqual(n.control_missing, ["/odom"])
                finally:
                    listener.destroy_node()
            finally:
                node.destroy_node()

    def test_recorder_cdr(self):
        import sys

        with TemporaryDirectory() as root, patch.dict(sys.modules, rosbag2_py=Mock()):
            out = Path(root) / "run"
            node = rec.TrialRecorder(parameter_overrides=[rt.Parameter("folder", value=str(out))])
            try:
                scan = LaserScan(
                    angle_min=-math.pi * 0.75, angle_increment=math.pi / 720, range_min=0.01, range_max=30.0
                )
                scan.ranges = [1.0] * 1081
                scan.header.stamp = node.get_clock().now().to_msg()
                node.record("/scan", serialize_message(scan))
                node.record(rec.SAMPLE, serialize_message(String(data='{"run_id":"run","phase":"checking"}')))
                self.assertEqual(node.bag.write.call_count, 2)
                self.assertEqual(len((out / "lidar-raw.jsonl").read_text().splitlines()), 2)
            finally:
                node.destroy_node()

    @unittest.skipUnless(importlib.util.find_spec("rosbag2_py"), "requires rosbag2_py")
    def test_mcap_reopen(self):
        import rosbag2_py as bag
        from sensor_msgs.msg import CompressedImage

        with TemporaryDirectory() as root:
            out = Path(root) / "record"
            node = rec.TrialRecorder(parameter_overrides=[rt.Parameter("folder", value=str(out))])
            try:
                stamp = node.get_clock().now().to_msg()
                scan = LaserScan(
                    angle_min=-math.pi * 0.75, angle_increment=math.pi / 720, range_min=0.01, range_max=30.0
                )
                scan.ranges = [1.0] * 1081
                scan.header.stamp = stamp
                camera = CompressedImage(format="jpeg", data=b"test")
                camera.header.stamp = stamp
                cross = String(
                    data=json.dumps(
                        {
                            "stamp_ns": stamp.sec * 10**9 + stamp.nanosec,
                            "tape_mm_deg": [1, 2, 3, 4],
                            "lens_mm": 150,
                        }
                    )
                )
                for topic, msg in [(rec.IMAGE, camera), ("/scan", scan), (rec.CROSS, cross)]:
                    node.record(topic, serialize_message(msg))
                node.finished = True
            finally:
                node.destroy_node()
            report = json.loads((out / "bag_check.json").read_text())
            self.assertFalse(report["missing"])
            self.assertEqual(report["counts"], {rec.IMAGE: 1, "/scan": 1, rec.CROSS: 1})
            reader = bag.SequentialReader()
            reader.open(
                bag.StorageOptions(uri=str(out / "bag"), storage_id="mcap"),
                bag.ConverterOptions("cdr", "cdr"),
            )
            self.assertEqual(rec.deserialize_message(reader.read_next()[1], CompressedImage), camera)

    def test_missing_current_is_not_motion_failure(self):
        import sys

        with TemporaryDirectory() as root:
            out = Path(root)
            result = out / "result.json"
            result.write_text('{"completed":true,"off":true}')
            topics = [rec.IMAGE, rec.CROSS, "/scan", rec.SAMPLE, "/odom", "/imu/data_raw", "/state/drive"]
            fake = Mock()
            reader = fake.SequentialReader.return_value
            reader.has_next.side_effect = [True] * len(topics) + [False]
            reader.read_next.side_effect = [
                (name, serialize_message(String(data="{}")), 0) for name in topics
            ]
            stub = SimpleNamespace(folder=out, execute=True, get_logger=Mock())
            with patch.dict(sys.modules, rosbag2_py=fake):
                rec.TrialRecorder.verify_bag(stub)
            stats = json.loads((out / "burst_check.json").read_text())
            self.assertFalse(stats["1"]["complete"])
            self.assertIsNone(stats["1"]["first_400ms_by_leg"]["back"])
            checks = json.loads((out / "bag_check.json").read_text())
            self.assertIn("/state/current_burst", checks["optional_missing"])
            self.assertFalse(checks["missing"])
            self.assertTrue(json.loads(result.read_text())["completed"])
