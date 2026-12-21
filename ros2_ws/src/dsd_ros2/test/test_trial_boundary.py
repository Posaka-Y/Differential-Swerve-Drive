import json
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import rclpy
from dsd_ros2 import octets
from dsd_ros2.bag_profiles import CONTROL_TOPICS
from dsd_ros2.central_bridge_node import CLOCK_DEGRADED, CentralBridge
from dsd_ros2.trial_runner_node import TrialRunner
from geometry_msgs.msg import TwistStamped
from launch import LaunchContext
from rclpy.parameter import Parameter
from rclpy.time import Time
from std_msgs.msg import UInt64MultiArray

from tools.dsd.telemetry import Telemetry
from tools.link import dsd_link as link

ROOT = Path(__file__).resolve().parents[1]


class Boundary(unittest.TestCase):
    def setUp(self):
        self.b = Mock(source="auto_exclusive", ground=False, owner=None, require_upper=False, sample=0)
        self.b.claim = lambda source: CentralBridge.claim(self.b, source)

    def test_delay_and_lock(self):
        fmt = link.LAYOUT[link.TELEOP_INPUT]
        msg = octets(fmt.pack(1, 70, 0, 0, 0, 0))
        with patch("dsd_ros2.central_bridge_node.time.time_ns", return_value=100_000_000):
            CentralBridge.teleop(self.b, msg, {"source_timestamp": 40_000_000})
            self.assertEqual(fmt.unpack(self.b.send.call_args.args[1])[1], 130)
            CentralBridge.teleop(self.b, msg, {"source_timestamp": 20_000_000})
            self.b.send_mode.assert_called_once_with(link.STOP)
        self.assertFalse(self.b.claim("twist"))
        self.b.send.assert_called_once()

    def test_twist_interlock(self):
        self.b.require_upper = True
        self.b.upper_ok_ns = None
        msg = TwistStamped()
        msg.header.frame_id = "base_link"
        self.b.get_clock.return_value.now.return_value = Time()
        CentralBridge.twist(self.b, msg)
        self.b.send.assert_not_called()
        with patch("dsd_ros2.central_bridge_node.time.time_ns", return_value=200_000_000):
            self.b.upper_ok_ns = 1
            CentralBridge.twist(self.b, msg)
            self.b.send.assert_not_called()
            self.b.upper_ok_ns = 199_000_000
            CentralBridge.twist(self.b, msg)
        self.b.send.assert_called_once()
        self.assertFalse(self.b.claim("teleop"))

    def test_clock_reset(self):
        b = self.b
        b.sync, b.telemetry = link.TimeSyncEstimator(), Telemetry("serial")
        for t in (1, 2):
            b.telemetry.synchronize(b.sync, t*10**9, t*10**6, t*10**6, t*10**9+2000)
        b.clock_degraded = False
        b.ros_offset = b.next_diag = b.epoch = b.hash = b.build_id = 0
        b.boot, b.power = 1, {}
        CentralBridge.publish_frame(b, link.STATE_FAST, 2000000, *([0.]*6), 0, 0, 0, CLOCK_DEGRADED, 0)
        self.assertFalse(b.sync.samples)
        b.diag.publish.assert_called_once()


class Runner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rclpy.init()

    @classmethod
    def tearDownClass(cls):
        rclpy.shutdown()

    def test_launch_and_runtime(self):
        launch = runpy.run_path(str(ROOT/"launch/robot.launch.py"))
        for path in (ROOT/"config/trials").glob("*.yaml"):
            ctx = LaunchContext()
            for action in launch["generate_launch_description"]().entities[:-1]:
                action.execute(ctx)
            ctx.launch_configurations.update(mode="trial", trial_config=str(path))
            names = [a.node_executable for a in launch["robot"](ctx)]
            self.assertIn("dsd_trial", names)
            self.assertNotIn("dsd_planner", names)
            runner = TrialRunner(parameter_overrides=[Parameter("trial_config", value=str(path))])
            try:
                runner.mode, runner.status, runner.chunks = Mock(), Mock(), Mock()
                runner.drive_fault = runner.central_fault = False
                def step(us, state, x=0., runner=runner):
                    runner.pose = complex(x), 0.
                    runner.drive_us = us
                    ns = runner.pose_ns = runner.diag_ns = runner.get_clock().now().nanoseconds
                    runner.update(UInt64MultiArray(data=[us, 2, state, 0, ns, 1]))
                step(10000, 0)
                step(20000, 2)
                step(60000, 2)
                step(80000, 3, .1)
                self.assertEqual(runner.deviations, 1)
                self.assertFalse(runner.done)
                step(100000, 3, .6)
                status = json.loads(runner.status.publish.call_args.args[0].data)
                self.assertTrue(status["safety_fault"])
                self.assertEqual(status["trial_config"], str(path))
                self.assertEqual(status["tolerance_m"], runner.plan.tolerance)
                self.assertIn("/trial/status", CONTROL_TOPICS)
                step(120000, 0)
                step(140000, 2)
                self.assertEqual([list(c.args[0].data) for c in runner.mode.publish.call_args_list],
                                 [[link.RUN_TRAJ], [link.STOP]])
            finally:
                runner.destroy_node()
