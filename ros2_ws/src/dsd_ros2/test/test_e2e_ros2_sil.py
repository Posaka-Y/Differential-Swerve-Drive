"""Jazzy DDS with a lockstep Central/plant process. No simulated subscribers."""

import math
import os
import time
import unittest
from itertools import groupby

import rclpy
from diagnostic_msgs.msg import DiagnosticArray
from dsd_ros2 import octets
from dsd_ros2.central_bridge_node import CentralBridge
from dsd_ros2.planner_node import DURATION, Planner, sample
from nav_msgs.msg import Odometry
from rclpy.executors import SingleThreadedExecutor
from rclpy.parameter import Parameter
from rclpy.time import Time
from sensor_msgs.msg import Imu, JointState
from std_msgs.msg import ByteMultiArray, UInt8MultiArray
from tf2_ros import Buffer, TransformListener

from tools.constants.robot_constants import ODOMETRY
from tools.link import dsd_link as link


class RosSil(unittest.TestCase):
    def test_figure8(self):
        os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"] = "LOCALHOST"
        rclpy.init(domain_id=97)
        self.addCleanup(rclpy.try_shutdown)
        bridge = CentralBridge(parameter_overrides=[Parameter("stepped", value=True)])
        planner = Planner(parameter_overrides=[Parameter("route", value="figure8")])
        probe = rclpy.create_node("sil_probe")
        executor = SingleThreadedExecutor()
        for node in (bridge, planner, probe):
            self.addCleanup(node.destroy_node)
            executor.add_node(node)
        self.addCleanup(executor.shutdown)
        tf = Buffer()
        self.listener = TransformListener(tf, probe)
        odom, joints, diag, imu = [], [], [], []
        for name, msg, log in [
            ("/odom", Odometry, odom),
            ("/joint_states", JointState, joints),
            ("/diagnostics", DiagnosticArray, diag),
            ("/imu/data_raw", Imu, imu),
        ]:
            probe.create_subscription(msg, name, log.append, 20)
        mode = probe.create_publisher(UInt8MultiArray, "/cmd/mode_req", 1)
        pad = probe.create_publisher(ByteMultiArray, "/cmd/teleop_input", 1)

        def until(done):
            deadline = time.monotonic() + 2
            while not done():
                if time.monotonic() > deadline:
                    self.fail(f"DDS timeout, odom={len(odom)}, chunks={planner.seq}, last={diag[-1:]}")
                executor.spin_once(timeout_sec=0.002)

        until(
            lambda: all(
                pub.get_subscription_count()
                for pub in (
                    bridge.odom,
                    bridge.state,
                    bridge.joints,
                    bridge.diag,
                    bridge.imu,
                    planner.chunks,
                    planner.mode,
                    mode,
                    pad,
                )
            )
        )

        def command(pub, msg):
            seq = bridge.seq
            pub.publish(msg)
            until(lambda: bridge.seq != seq)

        for i in range(820):
            if i % 2 == 0:
                data = link.LAYOUT[link.TELEOP_INPUT].pack(
                    i + 1, 0, link.CONNECTED | link.R1 | link.NEUTRAL, 0, 0, 0
                )
                command(pad, octets(data))
            if i == 4:
                command(mode, UInt8MultiArray(data=[link.ARM]))
            if i == 712:
                command(mode, UInt8MultiArray(data=[link.STOP]))
            old, expected = planner.seq, bridge.seq + 1
            bridge.synchronize()
            until(lambda n=i + 1: len(odom) == n and planner.last_us == n * 10000)
            if planner.seq != old:
                # Drain the DDS chunk and RUN request before advancing simulated time.
                until(lambda n=expected: bridge.seq == n + 1 + (planner.seq == 3))
            if i % 2 == 1:
                until(lambda n=i + 1: len(joints) == n // 2 and len(imu) == len(joints))
        self.assertTrue(tf.can_transform("odom", "base_link", Time()))
        self.assertTrue(tf.can_transform("base_link", "imu_link", Time()))
        self.assertTrue(tf.can_transform("base_link", "lidar_link", Time()))
        self.assertEqual(len(joints[-1].position), 10)
        self.assertGreater(max(abs(j.position[3]) for j in joints), 1.0)
        for a, b in zip(joints[-2].position[3:6], joints[-1].position[3:6]):
            self.assertAlmostEqual(a, b, places=5)
        self.assertEqual(
            tf.lookup_transform("base_link", "imu_link", Time()).transform.translation.x,
            ODOMETRY["imu_link"]["xyz_m"][0],
        )
        self.assertIsNotNone(planner.start_us)
        start = Time.from_msg(odom[0].header.stamp).nanoseconds + (planner.start_us - 10000) * 1000
        errors, total = [], []
        for m in odom:
            t = (Time.from_msg(m.header.stamp).nanoseconds - start) * 1e-9
            if t >= 0:
                p = m.pose.pose.position
                total.append(abs(complex(p.x, p.y) - sample("figure8", t)[0]) * 1000)
                if t <= DURATION["figure8"]:
                    errors.append(total[-1])
        self.assertEqual(len(errors), int(DURATION["figure8"] * 100) + 1)
        rms = math.sqrt(sum(e * e for e in errors) / len(errors))
        print(f"\nDDS figure8 2 m/s, n={len(errors)}, RMS={rms:.6f} mm, max={max(errors):.6f} mm")
        full_rms = math.sqrt(sum(e * e for e in total) / len(total))
        print(f"Including settle/STOP, n={len(total)}, RMS={full_rms:.6f} mm, max={max(total):.6f} mm")
        self.assertLess(rms, 20.0)
        self.assertLess(full_rms, 20.0)
        states = [{f.key: f.value for f in m.status[0].values} for m in diag]
        transitions = [k for k, _ in groupby(s["op_state"] for s in states)]
        self.assertEqual(transitions, ["0", "1", "2", "3", "4", "0"])
        self.assertEqual(
            [states[-1][k] for k in ("op_state", "motor_en", "op_reason", "drops")], ["0", "0", "1", "0"]
        )
        self.assertIn("battery_v", states[-1])
        self.assertEqual(states[-1]["gains_status"], "match")
        self.assertEqual(float(states[-1]["kp_xy"]), 4.5)
