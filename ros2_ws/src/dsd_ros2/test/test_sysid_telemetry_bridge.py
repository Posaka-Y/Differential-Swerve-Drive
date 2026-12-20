"""Exercise the bridge packet path without a transport or device."""

import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from dsd_ros2.bag_profiles import CONTROL_TOPICS
from dsd_ros2.central_bridge_node import CentralBridge

from tools.link import dsd_link as link


class SysidTelemetry(unittest.TestCase):
    def setUp(self):
        self.node = Mock(
            child=None,
            ros_offset=0,
            sysid_raw=None,
            last_drive=None,
            wheels=[0.0] * 3,
            upper=None,
        )
        self.node.sync.host_ns.side_effect = lambda us: us * 1000

    def packet(self, kind, *values):
        layout = link.LAYOUT[kind]
        CentralBridge.publish_frame(
            self.node, kind, *layout.unpack(layout.pack(*values))
        )

    def drive(self, us):
        self.packet(
            link.DRIVE_STATE,
            us,
            90,
            0,
            -90,
            60,
            -30,
            0,
            -1000,
            500,
            250,
            -750,
            -500,
            -250,
            *([0] * 13),
        )
        return json.loads(self.node.sysid_pub.publish.call_args.args[0].data)

    def test_signed_and_fresh(self):
        self.assertIn("/sysid/telemetry", CONTROL_TOPICS)
        base = self.drive(50000)
        self.assertEqual(
            base,
            {
                "t_central_us": 50000,
                "steer_rad": [math.pi / 2, 0, -math.pi / 2],
                "wheel_rad_s": [60 * math.tau / 60, -30 * math.tau / 60, 0],
                "current_a_cmd_a": [-1, 0.25, -0.5],
                "current_b_cmd_a": [0.5, -0.75, -0.25],
                "current_cmd_a": [-0.75, 0.5, -0.125],
            },
        )
        self.packet(
            link.IMU_ODOM_RAW, 200000, -0.25, 0.5, -1, 0, 0, 0, 1, 2, -3, 4, 5, 6, 0
        )
        self.assertEqual(self.drive(199999), dict(base, t_central_us=199999))
        self.assertEqual(
            self.drive(300000),
            dict(
                base,
                t_central_us=300000,
                j4_m_s=-0.25,
                j5_m_s=0.5,
                j6_m_s=-1,
                gyro_rad_s=-3,
            ),
        )
        self.assertEqual(self.drive(300001), dict(base, t_central_us=300001))
        self.assertEqual(self.node.sysid_pub.publish.call_count, 4)
        self.assertEqual(self.node.drive_state_pub.publish.call_count, 4)
        self.assertEqual(self.node.joints.publish.call_count, 4)
        self.node.imu.publish.assert_called_once()

    def test_recorded_packets(self):
        from simulation.sysid_pipeline.test_sysid_pipeline import check_v3
        from tools.bagpack.test_bagpack import v3_bag

        def telemetry(us, speeds, gyro, w, ma):
            self.packet(link.IMU_ODOM_RAW, us, *speeds, 0, 0, 0, 0, 0, gyro, 0, 0, 0, 0)
            self.packet(
                link.DRIVE_STATE,
                us,
                0,
                0,
                0,
                *([w * 60 / math.tau] * 3),
                *([ma, -ma] * 3),
                *([0] * 13),
            )
            return self.node.sysid_pub.publish.call_args.args[0].data

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bridge.mcap"
            v3_bag(path, telemetry)
            check_v3(self, path, 6)  # Wire speeds are float32.
