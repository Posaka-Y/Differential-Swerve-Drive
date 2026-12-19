import ast
import math
import os
import unittest
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import rclpy
from dsd_ros2.localization_node import Localization
from dsd_ros2.perception_node import markers
from dsd_ros2.planner_node import DURATION, chunk, sample
from dsd_ros2.teleop_node import TeleopMapper
from nav_msgs.msg import OccupancyGrid, Odometry
from sensor_msgs.msg import LaserScan
from visualization_msgs.msg import Marker

from tools.constants.robot_constants import ODOMETRY
from tools.link import dsd_link as link
from tools.localization.lidar_objects import BALL_SECTION_R, BASKET_D


class TeleopTest(unittest.TestCase):
    def setUp(self):
        self.pad = TeleopMapper()

    def update(self, **args):
        data, action, goal = self.pad.update(**args)
        seq, age, flags, *twist = link.LAYOUT[link.TELEOP_INPUT].unpack(data)
        self.assertEqual((seq, age), (self.pad.seq, 0))
        return action, flags, twist, goal

    def test_options_edge_and_circle_priority(self):
        self.assertIsNone(self.update(options=True)[0])
        self.update()
        self.assertEqual(self.update(options=True)[0], link.ARM)
        self.assertIsNone(self.update(options=True)[0])
        self.update()
        self.assertIsNone(self.update(options=True, axes=(1, 0, 0))[0])
        self.assertIsNone(self.update(options=True)[0])
        self.update()
        self.assertEqual(self.update(options=True, circle=True)[0], link.STOP)

    def test_l1_stationary_only_and_neutral_reset(self):
        feedback = (100.0, 15.0, -180.0, 1)
        moving = {"r1": True, "axes": (1.0, 0.0, 0.0)}
        self.assertEqual(self.update(axes=moving["axes"])[2][0], 0.0)
        self.assertEqual(self.update(**moving)[2][0], 1.0)
        _, flags, v, goal = self.update(l1=True, feedback=feedback, **moving)
        self.assertFalse(flags & link.R1)
        self.assertEqual(v, [0.0] * 3)
        self.assertIsNone(goal)
        self.update()
        self.assertIsNone(self.update(l1=True, stationary=True, feedback=feedback, **moving)[3])
        self.update()
        upper = dict(l1=True, stationary=True, feedback=feedback, axes=moving["axes"])
        self.assertEqual(self.update(**upper, toggle=True)[3], [101.0, 15.0, -180.0, 2.0, 0.0])
        self.assertEqual(self.update(**upper, toggle=True)[3][-2], 2.0)
        self.update(**upper)
        self.assertEqual(self.update(**upper, toggle=True)[3][-2], 1.0)
        self.assertEqual(self.update(**moving)[2][0], 0.0)
        self.update(r1=True)
        self.assertEqual(self.update(**moving)[2][0], 1.0)

    def test_disconnect_stop(self):
        self.update()
        action, flags, v, goal = self.update(connected=False, r1=True, axes=(1, 1, 1))
        self.assertEqual(action, link.STOP)
        self.assertFalse(flags & (link.CONNECTED | link.R1))
        self.assertEqual(v, [0.0] * 3)
        self.assertIsNone(goal)
        self.assertIsNone(self.update(options=True)[0])

    def test_homing_needs_a_continuous_neutral_second(self):
        args=dict(l1=True,home=True,stationary=True,feedback=(100.,15.,0.,1))
        for k in range(50):
            self.assertIsNone(self.update(**args,now_ns=k*20_000_000)[3])
        self.assertEqual(self.update(**args,now_ns=1_000_000_000)[3][-1],1.0)
        self.assertIsNone(self.update(**args,now_ns=1_090_000_000)[3])
        self.assertIsNone(self.update(**args,now_ns=1_110_000_000,axes=(1.,0.,0.))[3])
        self.assertIsNone(self.update(**args,now_ns=1_130_000_000,r1=True)[3])


class AdapterTest(unittest.TestCase):
    def test_chunks(self):
        for route in DURATION:
            data = chunk(route, 13, 47, 3000000, 1000000)
            self.assertEqual(link.CHUNK.unpack_from(data), (13, 47, 3000000, 3))
            segments = list(link.SEGMENT.iter_unpack(data[link.CHUNK.size :]))
            self.assertEqual(sum(s[0] for s in segments), 60000)
            for i, (us, x, vx, ax, jx, y, vy, ay, jy, *_) in enumerate(segments):
                h = us * 1e-6
                end = complex(x, y) + h * (
                    complex(vx, vy) + h * (complex(ax, ay) / 2 + h * complex(jx, jy) / 6)
                )
                self.assertLess(abs(end - sample(route, 2 + (i + 1) * h)[0]), 1e-6)
        self.assertAlmostEqual(abs(sample("figure8", 1.4)[1]), 2.0)
        # Inside the first curvature blend, from benchmark.cpp sample(Eight,1.5).
        self.assertAlmostEqual(sample("figure8", 1.5)[0], -1.2627699996240751 + 0.65275377130352485j)
        self.assertAlmostEqual(abs(sample("figure8", DURATION["figure8"])[0]), 0.0)
        self.assertEqual([sample("axis_cycle", t)[0] for t in (3, 6, 9, 12)], [-1j, 0, -0.8, 0])

    def test_scan_to_map_shadow(self):
        rclpy.init(domain_id=int(os.environ.get("ROS_DOMAIN_ID", 97)))
        self.addCleanup(rclpy.try_shutdown)
        node = Localization()
        self.addCleanup(node.destroy_node)
        node.pub = Mock()
        self.assertIsNone(node.tf)
        grid = OccupancyGrid()
        grid.header.frame_id = "map"
        grid.info.resolution = 0.02
        grid.info.width = grid.info.height = 102
        grid.info.origin.position.x = grid.info.origin.position.y = -1.02
        cells = np.zeros((102, 102), dtype=np.int8)
        cells[[0, -1], :] = cells[:, [0, -1]] = 100
        grid.data = cells.ravel().tolist()
        node.grid(grid)
        m = Odometry()
        m.header.stamp.sec = 1
        m.pose.pose.position.x = 0.04
        node.odom(m)
        scan = LaserScan(angle_min=-2.35, angle_increment=0.01, range_min=0.05, range_max=5.0)
        scan.header.stamp.sec = 1
        scan.header.frame_id = "lidar_link"
        a = scan.angle_min + np.arange(471) * scan.angle_increment
        x = ODOMETRY["lidar_link"]["xyz_m"][0]
        scan.ranges = np.minimum(
            (1 - x * np.sign(np.cos(a))) / np.abs(np.cos(a)), 1 / np.maximum(abs(np.sin(a)), 1e-9)
        ).tolist()
        node.scan(scan)
        m.header.stamp.nanosec = 10000000
        node.odom(m)
        out = node.pub.publish.call_args.args[0]
        self.assertEqual(out.header.frame_id, "map")
        self.assertEqual(out.header.stamp, m.header.stamp)
        self.assertEqual(node.core.last_match, 1.0)
        self.assertAlmostEqual(out.pose.position.x, 0.02, delta=0.003)

    def test_markers(self):
        scan = LaserScan(angle_min=-0.5, angle_increment=0.002, range_min=0.05, range_max=5.0)
        scan.header.frame_id = "lidar_link"
        a = scan.angle_min + np.arange(501) * scan.angle_increment
        r = np.full_like(a, np.inf)
        for angle, radius in [(-0.2, BALL_SECTION_R), (0.2, BASKET_D / 2)]:
            d = radius**2 - np.sin(a - angle) ** 2
            r[d > 0] = np.cos(a[d > 0] - angle) - np.sqrt(d[d > 0])
        scan.ranges = r.tolist()
        clear, ball, basket = markers(scan).markers
        self.assertEqual(
            (clear.action, ball.type, basket.type), (Marker.DELETEALL, Marker.SPHERE, Marker.CYLINDER)
        )
        self.assertEqual(ball.header, scan.header)
        self.assertAlmostEqual(ball.pose.position.y, math.sin(-0.2), places=4)
        self.assertAlmostEqual(basket.pose.position.x, math.cos(0.2), places=4)

    def test_launch_syntax(self):
        path = Path(__file__).resolve().parents[1] / "launch/robot.launch.py"
        ast.parse(path.read_text(), filename=str(path))
