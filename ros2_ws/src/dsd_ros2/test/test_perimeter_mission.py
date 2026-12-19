"""Offline fixed-frame admission and continuation checks."""
import json
import math
from pathlib import Path
import unittest
from unittest.mock import Mock

import numpy as np
import rclpy
from rclpy.parameter import Parameter
from std_msgs.msg import String, UInt64MultiArray
from dsd_ros2 import contract_msgs as cm
from dsd_ros2.localization_node import Localization
from dsd_ros2.planner_node import MapWindow, Planner, WaypointTrajectory
from tools.localization.core import Pose
from tools.localization.perimeter import PerimeterMatcher


def params(**kw):
    return [Parameter(k, value=v) for k, v in kw.items()]


MAP = str(Path(__file__).resolve().parents[4] / "output/sim-review/outer-frame-20261213/map.json")


class PerimeterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rclpy.init(args=[])
        cls.addClassCleanup(rclpy.try_shutdown)

    def test_invalid_initialization(self):
        valid = dict(outer_frame_map=MAP, init_x=2., init_y=0., init_yaw=0.)
        for k in ("init_x", "init_y", "init_yaw"):
            with self.subTest(k=k), self.assertRaises(ValueError):
                Localization(parameter_overrides=params(**{n: v for n, v in valid.items() if n != k}))
        node = Localization(parameter_overrides=params(**valid))
        self.addCleanup(node.destroy_node)
        self.assertIsInstance(node.core.matcher, PerimeterMatcher)
        self.assertFalse({"/map", "/initialpose"} & {s.topic_name for s in node.subscriptions})

    def test_known_start_and_inconsistent_visible_face(self):
        laser = Pose(.275, 0., 0.)
        line = np.linspace(-1., 1., 100)
        walls = np.vstack((np.column_stack((np.ones(100), line)),
                           np.column_stack((line*.8, np.full(100, 2.))),
                           np.column_stack((line*.8, np.full(100, -2.)))))
        matcher = PerimeterMatcher((6., 4.), check_start=True)
        start = Pose(2., 0., 0.)
        for yaw in (math.pi, math.pi / 2, .03):
            self.assertIsNone(matcher.match(walls, Pose(2., 0., yaw), laser).correction)
        wrong = walls.copy()
        wrong[100:200, 1] -= .25
        self.assertIsNone(matcher.match(wrong, start, laser).correction)
        self.assertTrue(matcher.check_start)
        self.assertEqual(matcher.match(walls, start, laser).reason, "accepted")
        self.assertFalse(matcher.check_start)
        partial = matcher.match(walls[:100], Pose(2.06, .04, 0.), laser)
        self.assertEqual(partial.reason, "accepted_partial")
        self.assertAlmostEqual(partial.correction.x, -.06)
        self.assertEqual(partial.correction.y, 0.)

    def planner(self, **kw):
        p = Planner(parameter_overrides=params(outer_frame_map=MAP, **kw))
        self.addCleanup(p.destroy_node)
        p.chunks = Mock()
        return p

    def feed(self, p, ns, mode, x=0.):
        p.pose_ns, p.pose = ns, (0j, 0.)
        p.pair_pose(ns, "odom", p.pose)
        p.localization_status(cm.encode_localization_status(cm.LocalizationStatusData(
            ns, "map", mode, True, mode == cm.MODE_FULL, True, .005, 100, False)))
        p.pair_pose(ns, "map", (complex(x), 0.))

    def test_far_wall_with_and_without_support(self):
        side = np.column_stack((np.linspace(-1., 1., 100), np.full(100, 2.)))
        end = np.column_stack((np.full(100, 3.), np.linspace(-1., 1., 100)))
        matcher = PerimeterMatcher((6., 4.))
        for offset, reason in [(0., "accepted"), (.38, "accepted_partial")]:
            points = np.vstack((side, end + [offset, 0]))
            m = matcher.match(points, Pose(.02, .01, 0.), Pose(.275, 0., 0.))
            self.assertEqual(m.reason, reason)
            self.assertAlmostEqual(m.correction.y, -.01)
            self.assertAlmostEqual(m.correction.x, 0. if offset else -.02)

    def test_partial_loss_recovery_and_stop(self):
        p = self.planner(control_source="mission")
        p.mission_update(0, 0, 1, 1, 2)
        p.plan_goal(String(data=json.dumps(dict(boot_id=1, epoch=1, frame_id="map",
                    waypoints=[dict(x=0, y=1, yaw=0)]))))
        self.feed(p, 1, cm.MODE_FULL)
        p.mission_update(0, 1, 1, 1, 3)
        self.feed(p, 20000001, cm.MODE_PARTIAL_WALL, .04)
        p.mission_update(20000, 20000001, 1, 1, 3)
        self.assertLess(p.window.speed.real, 0.)
        for i in range(2, 31):
            ns = 20000000*i + 1
            self.feed(p, ns, cm.MODE_LOST, .5)
            if i == 20:
                p.plan_goal(String(data=json.dumps(dict(boot_id=1, epoch=1, frame_id="map",
                            waypoints=[dict(x=0, y=.5, yaw=0)]))))
            p.mission_update(i*20000, ns, 1, 1, 3)
            self.assertEqual(p.target, (-.04+0j, 0.))
        self.feed(p, 620000001, cm.MODE_FULL, -.03)
        p.mission_update(620000, 620000001, 1, 1, 3)
        self.assertGreater(p.window.speed.real, 0.)
        self.assertEqual(p.chunks.publish.call_count, 32)
        p.mission_update(640000, 640000001, 1, 1, 1)
        self.feed(p, 660000001, cm.MODE_FULL)
        p.mission_update(660000, 660000001, 1, 1, 3)
        self.assertIsNone(p.plan)
        self.assertEqual(p.chunks.publish.call_count, 32)

    def test_unverified_start_does_not_prefill_or_restart(self):
        for frame, spec in [("odom", {"route": "hold"}), ("odom", {"route": "axis_cycle"}),
                            ("map", {"waypoints": [dict(x=0, y=1, yaw=0)]})]:
            p = self.planner(control_source="mission")
            p.mission_update(0, 0, 1, 1, 2)
            self.feed(p, 1, cm.MODE_ODOM_ONLY)
            p.plan_goal(String(data=json.dumps(dict(boot_id=1, epoch=1, frame_id=frame, **spec))))
            p.mission_update(0, 1, 1, 1, 2 if spec.get("route") == "hold" else 3)
            p.chunks.publish.assert_not_called()
            if spec.get("route") != "hold":
                self.feed(p, 2, cm.MODE_FULL)
                p.mission_update(20000, 2, 1, 1, 3)
                p.chunks.publish.assert_not_called()
            self.doCleanups()

    def test_relative_standalone(self):
        p = self.planner(route="axis_cycle")
        p.mode = Mock()
        p.update(UInt64MultiArray(data=[1, 1, 1, 0, 1, 1]))
        self.feed(p, 2, cm.MODE_FULL, 2.)
        p.update(UInt64MultiArray(data=[10000, 1, 2, 0, 2, 1]))
        self.feed(p, 20000002, cm.MODE_PARTIAL_WALL, 2.04)
        p.update(UInt64MultiArray(data=[30000, 1, 2, 0, 20000002, 1]))
        self.assertLess(p.window.speed.real, 0.)

    def test_stale_odom(self):
        p = self.planner(control_source="mission")
        p.mission_update(0, 0, 1, 1, 2)
        p.plan_goal(String(data=json.dumps(dict(boot_id=1, epoch=1, frame_id="odom",
                                              route="axis_cycle"))))
        self.feed(p, 1, cm.MODE_FULL)
        p.mission_update(0, 1, 1, 1, 3)
        self.assertIsNotNone(p.plan)
        for i in (1, 2):
            p.mission_update(i*100000, i*100000000, 1, 1, 3)
        self.assertIsNone(p.plan)

    def test_handoff_continuity_at_remote_pivot(self):
        path = WaypointTrajectory([(10., 3., 0.), (12., 4., .5)])
        window = MapWindow(path, .5, (0j, 0.), (1j, .2))
        for t in (.52, .54, .56):
            new = MapWindow(path, t, window.at(t), (-1j, -.5))
            self.assertAlmostEqual(new.sample(t).position, window.sample(t).position)
            self.assertAlmostEqual(new.sample(t).yaw, window.sample(t).yaw)
