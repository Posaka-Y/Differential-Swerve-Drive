"""Offline negative controls for the opt-in perimeter handoff."""
import json
import math
import unittest
from unittest.mock import Mock

import numpy as np
import rclpy
from rclpy.parameter import Parameter
from std_msgs.msg import String
from dsd_ros2 import contract_msgs as cm
from dsd_ros2.localization_node import Localization
from dsd_ros2.planner_node import MapWindow, Planner, WaypointTrajectory
from tools.localization.core import Pose
from tools.localization.perimeter import PerimeterMatcher


def params(**kw):
    return [Parameter(k, value=v) for k, v in kw.items()]


class GuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rclpy.init(args=[])
        cls.addClassCleanup(rclpy.try_shutdown)

    def test_invalid_initialization(self):
        valid = dict(matcher="perimeter", length_m=6., width_m=4., init_x=2., init_y=0.,
                     init_yaw=0., confirmed_heading_rad=0.)
        for k in set(valid) - {"matcher"}:
            with self.subTest(k=k), self.assertRaises(ValueError):
                Localization(parameter_overrides=params(**{n: v for n, v in valid.items() if n != k}))
        for angle in (math.pi, math.pi / 2):
            with self.assertRaises(ValueError):
                Localization(parameter_overrides=params(**(valid | dict(init_yaw=angle))))

    def test_two_axes_and_symmetric_start(self):
        laser = Pose(.275, 0., 0.)
        line = np.linspace(-1., 1., 100)
        walls = np.vstack((np.column_stack((np.ones(100), line)),
                           np.column_stack((line*.8, np.full(100, 2.))),
                           np.column_stack((line*.8, np.full(100, -2.)))))
        def reason(yaw, points=walls):
            p = Pose(2.*math.cos(yaw), 0., yaw)
            return PerimeterMatcher((6., 4.), guarded=True).match(points, p, laser).reason
        # A wrong independent confirmation cannot be detected in a symmetric field.
        self.assertEqual(reason(0.), "accepted")
        self.assertEqual(reason(math.pi), "accepted")
        self.assertNotEqual(reason(math.pi/2), "accepted")
        walls[:100, 0] -= .04
        self.assertEqual(reason(0.), "suspect_innovation")
        walls[:100, 0] += .04
        walls[100:200, 1] -= .04
        self.assertNotEqual(reason(0.), "accepted")
        self.assertEqual(reason(0., np.delete(walls, np.arange(100, 200, 2), axis=0)), "suspect_width")

    def test_partial_loss_and_no_auto_resume(self):
        for mode in (cm.MODE_ODOM_ONLY, cm.MODE_LOST, cm.MODE_PARTIAL_WALL, cm.MODE_FULL):
            with self.subTest(mode=mode):
                p = Planner(parameter_overrides=params(control_source="mission", require_perimeter=True))
                self.addCleanup(p.destroy_node)  # cleaned after each subtest
                p.chunks = Mock()
                p.mission_update(0, 0, 1, 1, 2)
                p.pose = 0j, 0.
                p.pose_ns = 1
                p.plan_goal(String(data=json.dumps(dict(boot_id=1, epoch=1, frame_id="map",
                            waypoints=[dict(x=0, y=1, yaw=0)]))))
                def status(ns, m, y):
                    p.localization_status(cm.encode_localization_status(cm.LocalizationStatusData(
                        ns, "map", m, True, y, True, .005, 100, False)))
                p.pair_pose(1, "odom", p.pose)
                p.pair_pose(2, "map", p.pose)
                status(1, cm.MODE_FULL, True)
                self.assertIsNone(p.map_transform)
                p.pair_pose(1, "map", p.pose)
                p.mission_update(10000, 1, 1, 1, 3)
                self.assertIsNotNone(p.plan)
                status(2, mode, False)
                self.assertIsNone(p.plan)
                status(3, cm.MODE_FULL, True)
                for tag in ("odom", "map"):
                    p.pair_pose(3, tag, p.pose)
                p.mission_update(30000, 3, 1, 1, 3)
                self.assertEqual(p.chunks.publish.call_count, 1)
                self.doCleanups()

    def test_handoff_continuity_at_remote_pivot(self):
        path = WaypointTrajectory([(10., 3., 0.), (12., 4., .5)])
        window = MapWindow(path, .5, (0j, 0.), (1j, .2))
        for t in (.52, .54, .56):
            new = MapWindow(path, t, window.at(t), (-1j, -.5))
            self.assertAlmostEqual(new.sample(t).position, window.sample(t).position)
            self.assertAlmostEqual(new.sample(t).yaw, window.sample(t).yaw)
