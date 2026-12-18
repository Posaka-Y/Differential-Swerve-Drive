"""Regression tests for map alignment, batch tracking and capture-time projection."""

import math
import unittest
from unittest.mock import Mock, patch

import numpy as np
import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav_msgs.msg import Odometry
from rclpy.parameter import Parameter
from sensor_msgs.msg import Image, JointState
from std_msgs.msg import UInt64MultiArray

from dsd_ros2 import camera_detector_node as camera, contract_msgs as cm, frames, rotation
from dsd_ros2 import world_model_node as world
from dsd_ros2.localization_node import Localization, _set_xy_covariance
from tools.constants import camera_calibration
from tools.localization.core import GridMatcher, Match, Scan


def odom(ms, x=0.0):
    msg = Odometry()
    msg.header.stamp.sec = 1
    msg.header.stamp.nanosec = ms * 1_000_000
    msg.pose.pose.position.x = x
    msg.pose.pose.orientation.w = 1.0
    return msg


class NodeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rclpy.init(args=[])
        cls.addClassCleanup(rclpy.try_shutdown)

    def localization(self, **overrides):
        node = Localization(parameter_overrides=[Parameter(k, value=v) for k, v in overrides.items()])
        self.addCleanup(node.destroy_node)
        node.pub, node.pose_pub, node.status_pub = Mock(), Mock(), Mock()
        return node

    def test_status_without_odom_callback(self):
        node = self.localization()
        node.get_clock = Mock()

        def mode(ms):
            node.get_clock.return_value.now.return_value.nanoseconds = 10**9 + 10**6 * ms
            node.publish_status()
            return cm.decode_localization_status(node.status_pub.publish.call_args.args[0]).mode

        self.assertEqual(mode(0), cm.MODE_LOST)
        node.odom(odom(0))
        self.assertEqual(mode(50), cm.MODE_ODOM_ONLY)
        self.assertEqual(mode(101), cm.MODE_LOST)
        node.odom(odom(110))
        self.assertEqual(mode(120), cm.MODE_LOST)

    def test_start_pose_twist_and_first_boot_after_odom(self):
        node = self.localization(init_x=1.0, init_y=-2.0, init_yaw=math.pi / 2)
        msg = odom(0, 3.0)
        msg.twist.twist.linear.x = 1.5
        msg.twist.twist.linear.y = 0.5
        msg.twist.twist.angular.z = -0.2
        node.odom(msg)
        self.assertEqual(node.core.generation, (0, 0, 0))
        self.assertEqual(node.core.history[-1].body_twist, (1.5, 0.5, -0.2))
        pose = node.core.estimate(1.01, predict_to_now=True).map_T_base
        self.assertAlmostEqual(pose.x, 0.995, places=4)
        self.assertAlmostEqual(pose.y, -1.985, places=4)
        self.assertAlmostEqual(pose.yaw, math.pi / 2 - 0.002)
        node.central_state(UInt64MultiArray(data=[1, 2, 3, 4, 5, 7]))
        node.odom(odom(10, 3.1))
        self.assertEqual(node.core.generation, (7, 0, 0))
        pose = node.core.estimate(1.01).map_T_base
        self.assertAlmostEqual(pose.x, 1.0)
        self.assertAlmostEqual(pose.y, -1.9)

    def test_legacy_odom_start_and_reseed_while_running(self):
        node = self.localization()
        node.odom(odom(0, 3.0))
        self.assertEqual(node.core.estimate(1.0).map_T_base.x, 3.0)
        init = PoseWithCovarianceStamped()
        init.header.frame_id = "map"
        init.pose.pose.orientation.w = 1.0
        init.pose.pose.position.y = 2.0
        node.initialpose(init)
        node.odom(odom(10, 3.1))
        node.odom(odom(20, 3.2))
        pose = node.core.estimate(1.02).map_T_base
        self.assertAlmostEqual(pose.x, 0.1)
        self.assertAlmostEqual(pose.y, 2.0)

    def test_reboot_blocks_until_valid_initialpose(self):
        node = self.localization(init_x=0.0)
        node.central_state(UInt64MultiArray(data=[1, 2, 3, 4, 5, 7]))
        node.odom(odom(0, 3.0))
        self.assertAlmostEqual(node.core.estimate(1.0).map_T_base.x, 0.0)
        node.central_state(UInt64MultiArray(data=[1, 2, 3, 4, 5, 8]))
        node.odom(odom(10))
        self.assertTrue(node.core.generation_changed)
        init = PoseWithCovarianceStamped()
        init.pose.pose.orientation = rotation(-1.2)
        init.header.frame_id = "odom"
        node.initialpose(init)
        init.header.frame_id = "map"
        init.pose.pose.position.x = math.nan
        node.initialpose(init)
        init.pose.pose.position.x = -0.3
        init.pose.pose.orientation.w = math.inf
        node.initialpose(init)
        init.pose.pose.orientation.w = init.pose.pose.orientation.z = 0.0
        node.initialpose(init)
        node.odom(odom(20))
        self.assertEqual(node.pub.publish.call_count, 1)
        init.pose.pose.orientation = rotation(-1.2)
        node.initialpose(init)
        node.odom(odom(30, 2.0))
        self.assertEqual(node.core.generation, (8, 0, 0))
        self.assertFalse(node.core.generation_changed)
        pose = node.core.estimate(1.03).map_T_base
        self.assertAlmostEqual(pose.x, -0.3)
        self.assertAlmostEqual(pose.yaw, -1.2)

    def test_wall_normal_from_match_drives_status_and_covariance(self):
        node = self.localization()
        for axis in (0, 1):
            with self.subTest(axis=axis):
                init = PoseWithCovarianceStamped()
                init.header.frame_id = "map"
                init.pose.pose.orientation.w = 1.0
                node.initialpose(init)
                occupied = np.zeros((200, 200), bool)
                occupied[:, 150:] = True
                if axis == 1:
                    occupied = occupied.T
                node.core.matcher = GridMatcher(occupied, ~occupied, (-2.0, -2.0), 0.02)
                node.odom(odom(0))
                angles = np.linspace(-0.6, 0.6, 101)
                ranges = (1.0 - (node.core.mount.x, node.core.mount.y)[axis]) / np.cos(angles)
                node.pending = Scan(1.0, angles[0] + axis * math.pi / 2, 0.012, 0.0, 0.05, 4.0, ranges)
                node.odom(odom(10))
                # A rejected scan must not overwrite an unexpired wall constraint.
                node.pending = Scan(1.01, 0.0, 0.01, 0.0, 0.05, 4.0, np.ones(3))
                node.odom(odom(20))
                node.get_clock = Mock()
                node.get_clock.return_value.now.return_value.nanoseconds = 1_020_000_000
                node.publish_status()
                status = cm.decode_localization_status(node.status_pub.publish.call_args.args[0])
                self.assertEqual(status.mode, cm.MODE_PARTIAL_WALL)
                self.assertEqual((status.constrained_x, status.constrained_y), (axis == 0, axis == 1))
                cov = node.pose_pub.publish.call_args.args[0].pose.covariance
                idx = [0, 1, 5]
                np.testing.assert_allclose(np.reshape(cov, (6, 6))[np.ix_(idx, idx)],
                                           node.core.estimate(1.02).covariance)
                self.assertLess(cov[7 * axis], .005**2)
                self.assertAlmostEqual(cov[7 * (1 - axis)], .008**2)

    def test_oblique_wall_keeps_tangent_uncertainty(self):
        cov = [0.0] * 36
        match = Match("accepted_partial", wall_normal_xy=(math.sqrt(0.5), math.sqrt(0.5)))
        self.assertEqual(_set_xy_covariance(cov, cm.MODE_PARTIAL_WALL, match), (True, True))
        self.assertAlmostEqual(cov[1], -0.12)
        self.assertEqual(cov[1], cov[6])
        np.testing.assert_allclose(np.linalg.eigvalsh([[cov[0], cov[1]], [cov[6], cov[7]]]), [0.01, 0.25])

    def test_camera_uses_interpolated_joints_for_ball_and_rim(self):
        node = camera.CameraDetector()
        self.addCleanup(node.destroy_node)
        node.pub = Mock()
        for sec, z, r, theta in [(1, 0.2, 0.1, -2.0), (3, 0.3, 0.2, -4.0)]:
            msg = JointState(name=["z_link", "r_link", "link", "gripper_link"],
                             position=frames.upper_si_to_urdf_joints(z, r, theta, 1))
            msg.header.stamp.sec = sec
            node._on_joints(msg)
        img = Image(height=1, width=1344, step=4032, encoding="rgb8", data=bytes(4032))
        img.header.stamp.sec = 2
        detector = Mock()
        detector.detect_supply_balls.return_value = [{"center_px": (800, 400), "color": "blue"}]
        detector.detect_basket_rim.return_value = {"center_px": (800, 400)}
        optics = Mock()
        optics.world_slopes.return_value = (0.2, -0.1)
        with patch.object(camera, "_perception", return_value=(optics, detector)):
            node._on_image(img)
        batch = cm.decode_detected_array(node.pub.publish.call_args.args[0])
        self.assertEqual([o.kind for o in batch.objects], [cm.KIND_BALL, cm.KIND_BASKET])
        for obj in batch.objects:
            depth = camera_calibration.camera_height_m(node.cfg, 0.25) - obj.z
            xy = complex(0.15 + 0.1 * depth, -0.2 * depth) * complex(math.cos(-3), math.sin(-3))
            self.assertAlmostEqual(obj.x, xy.real, places=6)
            self.assertAlmostEqual(obj.y, xy.imag, places=6)

    def test_zero_reference_and_verified_mount(self):
        cfg = camera_calibration.load()
        self.assertEqual(camera.camera_pose_in_base(cfg, 0.0, 0.0), ((0.0, 0.0), 0.0))
        cad = cfg["extrinsics"]["mount_to_parent_cad"]
        cad["r_offset_verified"] = True
        cad["xyz_m"] = [0.03, 0.01, -0.05]
        xy, yaw = camera.camera_pose_in_base(cfg, 0.2, math.pi / 2)
        np.testing.assert_allclose(xy, (0.01, 0.25))
        self.assertEqual(yaw, math.pi / 2)


def balls(stamp, *xs, frame="odom"):
    return cm.DetectedObjectArrayData(stamp, frame, [
        cm.DetectedObjectData(cm.KIND_BALL, cm.COLOR_RED, cm.SOURCE_CAMERA, x, 0.0) for x in xs
    ])


class WorldModelTest(unittest.TestCase):
    def test_history_endpoints_and_dropped_detections(self):
        tracker = world.WorldModelTracker()
        lookup = tracker.odom.lookup
        self.assertIsNone(lookup(0))
        self.assertFalse(tracker.ingest(balls(0, 0.2, frame="base_link")).targets)
        tracker.add_odom(1_000_000_000, 1.0, 0.0, 0.0)
        for stamp in (749_999_999, 1_250_000_001):
            self.assertIsNone(lookup(stamp))
            self.assertFalse(tracker.ingest(balls(stamp, 0.2, frame="base_link")).targets)
        self.assertEqual(lookup(750_000_000), (1.0, 0.0, 0.0))
        self.assertEqual(lookup(1_250_000_000), (1.0, 0.0, 0.0))
        tracker.add_odom(2_000_000_000, 2.0, 0.0, 0.0)
        self.assertIsNone(lookup(2_000_000_001, max_extrap_ns=0))
        self.assertEqual(lookup(1_500_000_000), (1.5, 0.0, 0.0))
        self.assertEqual(tracker.ingest(balls(1_500_000_000, 0.2, frame="base_link")).targets[0].x, 1.7)
        missed = tracker.ingest(balls(2_300_000_000, 0.5, frame="base_link"))
        self.assertEqual([t.last_seen_ns for t in missed.targets], [1_500_000_000])
        self.assertFalse(tracker.ingest(balls(4_000_000_000, 0.5, frame="base_link")).targets)

    def test_minimum_cost_dense_balls_and_scipy_fallback(self):
        for solver in (world.linear_sum_assignment, None):
            with self.subTest(solver=solver), patch.object(world, "linear_sum_assignment", solver):
                tracker = world.WorldModelTracker(alpha=1.0)
                tracker.ingest(balls(0, 0.0, 0.07))
                # First detection is closer to ID 1, but ID 2 cannot reach the second.
                result = tracker.ingest(balls(10_000_000, 0.03, -0.03))
                self.assertEqual([(t.track_id, t.x) for t in result.targets], [(1, -0.03), (2, 0.03)])
                # Both permutations are feasible, with different total distances.
                result = tracker.ingest(balls(20_000_000, 0.005, 0.04))
                np.testing.assert_allclose([t.x for t in result.targets], [0.005, 0.04])

    def test_incompatible_colors_and_expired_tracks(self):
        tracker = world.WorldModelTracker()
        tracker.ingest(balls(0, 0.0))
        blue = balls(1, 0.0)
        blue.objects[0].color = cm.COLOR_BLUE
        self.assertEqual(len(tracker.ingest(blue).targets), 2)
        result = tracker.ingest(balls(2_000_000_000, 0.0))
        self.assertEqual([t.track_id for t in result.targets], [3])


if __name__ == "__main__":
    unittest.main()
