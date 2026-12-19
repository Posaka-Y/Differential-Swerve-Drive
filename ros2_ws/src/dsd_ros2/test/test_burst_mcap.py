"""Feed the five-MCU ARM test's USB output through the ROS bridge and MCAP writer."""

import importlib.util
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import rclpy
from dsd_ros2 import roundtrip_node as rt
from dsd_ros2.trial_recorder_node import TrialRecorder
from rclpy.parameter import Parameter
from rclpy.serialization import deserialize_message
from std_msgs.msg import String

from tools.trace_v3 import link, summarize_bursts

FIXTURE = Path(__file__).resolve().parents[4] / "firmware/build/burst-fixture.bin"


@unittest.skipUnless(
    FIXTURE.exists() and importlib.util.find_spec("rosbag2_py"), "build ARM burst fixture and install rosbag2"
)
class BurstTransport(unittest.TestCase):
    def test_dds_to_mcap(self):
        import rosbag2_py as bag

        os.environ.setdefault("ROS_DOMAIN_ID", "176")
        rclpy.init()
        self.addCleanup(rclpy.try_shutdown)
        with tempfile.TemporaryDirectory() as tmp, open(os.devnull, "rb") as fd:
            folder = Path(tmp) / "burst"
            recorder = TrialRecorder(parameter_overrides=[Parameter("folder", value=str(folder))])
            serial = Mock()
            serial.Serial.return_value.fileno.return_value = fd.fileno()
            serial.Serial.return_value.write.side_effect = len
            original = rt.RoundTripBridge.declare_parameter

            def param(node, key, value=None, *a, **kw):
                return original(node, key, "burst" if key == "run_id" else value, *a, **kw)

            with (
                patch.dict(sys.modules, serial=serial),
                patch.object(rt, "find_dualsense", return_value=Mock()),
                patch.object(rt.RoundTripBridge, "synchronize"),
                patch.object(rt.RoundTripBridge, "declare_parameter", param),
            ):
                bridge = rt.RoundTripBridge()
            try:
                deadline = time.monotonic() + 3
                while not bridge.burst_pub.get_subscription_count() and time.monotonic() < deadline:
                    rclpy.spin_once(recorder, timeout_sec=0.01)
                self.assertGreater(bridge.burst_pub.get_subscription_count(), 0)
                decoder = link.Decoder()
                data = FIXTURE.read_bytes()
                for pos in range(0, len(data), 4096):
                    packets = decoder.feed(data[pos : pos + 4096])
                    bridge._publish_batch(time.monotonic_ns(), packets)
                    for _ in range(45):
                        rclpy.spin_once(recorder, timeout_sec=0)
                self.assertEqual(decoder.drops, 0)
                end = time.monotonic() + 0.3
                while time.monotonic() < end:
                    rclpy.spin_once(recorder, timeout_sec=0.001)
            finally:
                bridge.destroy_node()
                recorder.destroy_node()
            reader = bag.SequentialReader()
            reader.open(
                bag.StorageOptions(uri=str(folder / "bag"), storage_id="mcap"),
                bag.ConverterOptions("cdr", "cdr"),
            )
            records = []
            while reader.has_next():
                topic, raw, _ = reader.read_next()
                if topic == "/state/current_burst":
                    records.append(json.loads(deserialize_message(raw, String).data))
            self.assertEqual(len(records), 1086)
            self.assertTrue(all(v["complete"] for v in summarize_bursts(records).values()))
            self.assertTrue(all(r["boot"] == 9 and r["epoch"] == 1 for r in records))
