"""Offline planner/mission integration with ROS messages and a controlled Central clock."""

import cmath
import json
import math
import unittest
from pathlib import Path
from unittest.mock import Mock

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav_msgs.msg import Odometry
from rclpy.parameter import Parameter, parameter_dict_from_yaml_file
from rclpy.time import Time
from std_msgs.msg import String, UInt8MultiArray, UInt64MultiArray
from tools.constants.robot_constants import DRIVE
from tools.link import dsd_link as link

from dsd_ros2 import contract_msgs as cm
from dsd_ros2 import rotation
from dsd_ros2.mission_node import MissionNode
from dsd_ros2.planner_node import Planner, WaypointTrajectory, chunk


class TrajectoryTest(unittest.TestCase):
    def test_limits_and_continuity(self):
        trajectory = WaypointTrajectory([(0, 0, 3), (2, 1, -3), (2, 1, 0)], 100, 100)
        self.assertGreater(trajectory.sample(trajectory.times[1]).yaw, math.pi)
        for t in trajectory.times:
            ref = trajectory.sample(t)
            self.assertEqual(
                (ref.velocity, ref.acceleration, ref.jerk, ref.omega, ref.alpha),
                (0j,) * 5,
            )
        for i in range(1001):
            ref = trajectory.sample(trajectory.duration * i / 1000)
            for module in DRIVE["modules"]:
                offset = complex(module["x_m"], module["y_m"]) * cmath.exp(1j * ref.yaw)
                speed = abs(ref.velocity + 1j * ref.omega * offset)
                rpm = 60 * speed / (math.tau * DRIVE["wheel_radius_m"] * DRIVE["drive_ratio"])
                self.assertLessEqual(rpm, DRIVE["planned_motor_rpm"] + 1e-9)

    def test_yaw_wire_and_derivatives(self):
        path = WaypointTrajectory([(0, 0, 0), (1, 1, 1)], 0.8, 0.5)
        self.assertLessEqual(path.sample(path.duration / 2).omega, 0.5)
        ref = path.sample(1)
        left, right = path.sample(0.99999), path.sample(1.00001)
        for derivative, start, end in [
            (ref.velocity, left.position, right.position),
            (ref.acceleration, left.velocity, right.velocity),
            (ref.jerk, left.acceleration, right.acceleration),
            (ref.alpha, left.omega, right.omega),
        ]:
            self.assertLess(abs(derivative - (end - start) / 0.00002), 1e-7)
        values = link.SEGMENT.unpack_from(chunk(path, 3, 2, 1000000, 0), link.CHUNK.size)
        end = path.sample(1.02)
        # Both velocities are linear over the segment and meet the next one.
        for actual, expected in zip(
            values[-3:], (ref.yaw, ref.omega, (end.omega - ref.omega) / 0.02)
        ):
            self.assertAlmostEqual(actual, expected, places=6)
        _, x, vx, ax, jx, y, vy, ay, jy, *_ = values
        self.assertAlmostEqual(vx + 0.02 * ax, end.velocity.real, places=6)
        self.assertAlmostEqual(vy + 0.02 * ay, end.velocity.imag, places=6)
        self.assertEqual((jx, jy), (0, 0))
        self.assertLess(abs(complex(x, y) + 0.02 * complex(vx, vy)
                            + 0.0002 * complex(ax, ay) - end.position), 2e-5)

    def test_turning_stop_does_not_spin_wheels(self):
        # 1 m + 90 deg. Mixed polynomial orders used to demand 1750 deg/s here.
        path = WaypointTrajectory([(0, 0, 0), (1, 1, math.pi / 2), (0, 0, 0)])
        peak = 0.0
        for phase in range(0, 20000, 1000):
            for i in range(math.ceil(path.duration * 50) + 2):
                raw = chunk(path, i + 1, 1, 40000 + 20000 * i, 60000 + phase)
                _, _, vx, ax, jx, _, vy, ay, jy, psi, w, alpha = link.SEGMENT.unpack_from(
                    raw, link.CHUNK.size
                )
                for t in (0, 0.005, 0.01, 0.015):
                    v = complex(vx, vy) + t * complex(ax, ay) + t * t / 2 * complex(jx, jy)
                    a, rate = complex(ax, ay) + t * complex(jx, jy), w + t * alpha
                    turn = cmath.exp(1j * (psi + t * w + t * t / 2 * alpha))
                    for m in DRIVE["modules"]:
                        arm = complex(m["x_m"], m["y_m"]) * turn
                        u = v + 1j * rate * arm
                        if abs(u) > 0.001:
                            du = a + (1j * alpha - rate**2) * arm
                            peak = max(peak, abs(math.degrees((du / u).imag - rate)))
        self.assertLess(peak, 200)


class IntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rclpy.init()

    @classmethod
    def tearDownClass(cls):
        rclpy.shutdown()

    def setUp(self):
        self.ns = 1_000_000_000
        self.planner = Planner(parameter_overrides=[Parameter("control_source", value="mission")])
        self.addCleanup(self.planner.destroy_node)
        self.mission = MissionNode()
        self.addCleanup(self.mission.destroy_node)
        self.assertNotIn("/cmd/mode_req", [pub.topic_name for pub in self.planner.publishers])
        self.assertIn("/mission/plan_goal", [sub.topic_name for sub in self.planner.subscriptions])
        self.mission.get_clock = Mock()
        self.mission.get_clock.return_value.now.side_effect = lambda: Time(nanoseconds=self.ns)
        self.mission.mode_pub = Mock()
        self.mission.goal_pub = Mock()
        self.mission.goal_pub.publish.side_effect = self.planner.plan_goal
        self.planner.chunks = Mock()
        self.step(2)

    def step(self, state=3, boot=10, epoch=2, map_pose=None):
        self.ns += 20_000_000
        odom = Odometry()
        odom.header.frame_id = "odom"
        odom.header.stamp = Time(nanoseconds=self.ns).to_msg()
        odom.pose.pose.orientation.w = 1.0
        if map_pose:
            pose = PoseWithCovarianceStamped()
            pose.header.frame_id = "map"
            pose.header.stamp = odom.header.stamp
            pose.pose.pose.position.x, heading = map_pose
            pose.pose.pose.orientation = rotation(heading)
            self.planner.localization(pose)
        self.planner.odom(odom)
        self.mission._odom(odom)
        msg = UInt64MultiArray(data=[self.ns // 1000, epoch, state, 0, self.ns, boot])
        self.planner.update(msg)
        self.mission._central(msg)

    def start(self, **plan):
        self.ns += 1
        event = dict(action="start", stamp_ns=self.ns, boot_id=10, epoch=2, **plan)
        self.mission._event(String(data=json.dumps(event)))
        self.step()

    def segment(self):
        payload = b"".join(self.planner.chunks.publish.call_args.args[0].data)
        seq, epoch, _, count = link.CHUNK.unpack_from(payload)
        self.assertEqual((seq, epoch, count), (self.planner.seq, 2, 3))
        return link.SEGMENT.unpack_from(payload, link.CHUNK.size)

    def test_collect_then_stop(self):
        self.start()
        self.step()
        self.assertEqual(self.segment()[1:], (0.0,) * 11)
        ball = cm.TrackedTargetData(
            7, cm.KIND_BALL, cm.COLOR_RED, cm.SOURCE_FUSED, 2, 1, last_seen_ns=self.ns
        )
        self.mission._targets(cm.encode_tracked_array(cm.TrackedTargetArrayData(self.ns, "odom", [ball])))
        self.step()
        self.assertEqual(self.planner.plan.sample(100).position, 2 + 1j)
        self.mission.mode_pub.publish.assert_called_once()
        self.assertEqual(list(self.mission.mode_pub.publish.call_args.args[0].data), [link.RUN_TRAJ])
        seq = self.planner.seq
        self.planner.mode_request(UInt8MultiArray(data=[link.STOP]))
        self.planner.plan_goal(self.mission.goal_pub.publish.call_args.args[0])
        self.step()
        self.assertEqual(self.planner.seq, seq)

    def test_session_change_cancels_named_route(self):
        self.mission.fsm.route = "figure8"
        self.start()
        self.step()
        self.assertEqual(self.planner.plan, "figure8")
        seq = self.planner.seq
        self.step(epoch=3)
        self.planner.plan_goal(self.mission.goal_pub.publish.call_args.args[0])
        self.step(epoch=3)
        self.assertEqual(self.planner.seq, seq)

    def test_wrong_boot_and_invalid_goal(self):
        self.start()
        self.step()
        seq = self.planner.seq
        self.planner.plan_goal(
            String(data=json.dumps({"boot_id": 11, "epoch": 2, "route": "straight", "frame_id": "odom"}))
        )
        self.step()
        self.assertEqual(self.planner.seq, seq)
        self.planner.plan_goal(String(data="null"))
        self.assertIsNone(self.planner.plan)

    def test_map_transform_rate_and_expiry(self):
        self.start(frame_id="map", waypoints=[{"x": 10, "y": 1, "yaw": math.pi / 2}])
        self.step(map_pose=(10.0, math.pi / 2))
        initial = self.segment()
        self.assertAlmostEqual(initial[1], 0)
        self.assertAlmostEqual(initial[-3], 0)
        self.step(map_pose=(12.0, 0.0))
        updated = self.segment()
        self.assertAlmostEqual(math.hypot(updated[1], updated[5]), 0.02, places=6)
        self.assertAlmostEqual(updated[-3], 0.03, places=6)
        for _ in range(9):
            self.step()
        self.assertIsNone(self.planner.plan)
        seq = self.planner.seq
        self.step(map_pose=(10.0, 0.0))
        self.assertEqual(self.planner.seq, seq)

    def test_profiles_parse_with_ros(self):
        for name, transport in (("sim", "pipe"), ("field", "serial")):
            path = Path(__file__).resolve().parents[1] / "config" / (name + ".yaml")
            params = parameter_dict_from_yaml_file(str(path), target_nodes=["dsd_central_bridge"])
            self.assertEqual(params["transport"].value.string_value, transport)

    def test_stop_before_running_discards_pending_goal(self):
        self.mission.fsm.route = "straight"
        self.start()
        self.step(state=4)
        self.step()
        self.assertIsNone(self.planner.plan)

    def test_invalid_waypoint_does_not_start(self):
        self.start(frame_id="map", waypoints=[{"x": float("inf"), "y": 0, "yaw": 0}])
        self.mission.mode_pub.publish.assert_not_called()
