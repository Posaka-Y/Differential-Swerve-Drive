"""Offline, no device discovery or live ROS graph outside the test domain."""
import json
import time
import unittest
from unittest.mock import Mock

import rclpy
from rclpy.parameter import Parameter
from std_msgs.msg import UInt64MultiArray

from dsd_ros2.multi_trial import MultiTrial
from dsd_ros2.trial_runner_node import TrialRunner
from tools.link import dsd_link as link


class MultiTests(unittest.TestCase):
    def test_presets(self):
        for name, rounds in (("hold",5),("repeat30",3),("speeds",8),("all",16)):
            plan=MultiTrial(name)
            self.assertEqual(len(plan.legs),rounds*2)
            self.assertEqual(plan.sample(100000).position,0j)
            for condition, _, back, leg in plan.legs:
                self.assertEqual(leg.sample(leg.duration).position, 0 if back else condition.distance)

    def test_retry_is_measured(self):
        p=MultiTrial("hold")
        def observe(t, rpm):
            p.observe(t,0j,0,(0,0,0),(0,rpm,0))
        observe(0,0)
        observe(4.9,5)
        observe(5,0)
        self.assertIsNone(p.depart)
        observe(9.99,0)
        self.assertIsNone(p.depart)
        observe(10,0)
        self.assertGreater(p.depart,10)
        self.assertEqual(p.events[0]["units"],[2])
        self.assertEqual(p.windows[0]["still_since"],5)
        self.assertEqual(p.windows[0]["start"],5.5)
        self.assertEqual(p.windows[0]["end"],9.9)
        with self.assertRaises(RuntimeError):
            observe(10,0)

    def test_no_lookahead_past_hold(self):
        p=MultiTrial("repeat30")
        p.observe(0,0j,0,(0,0,0),(0,0,0))
        p.observe(3,0j,0,(0,0,0),(0,0,0))
        end=p.depart+p.legs[0][3].duration
        self.assertEqual(p.sample(end+1000).position,.8)
        p.observe(end,.8,0,(0,0,0),(0,0,0))
        p.observe(end+2,.8,0,(0,0,0),(0,4,0))
        with self.assertRaisesRegex(RuntimeError,"再回転"):
            p.observe(end+2.51,.8,0,(0,0,0),(0,4,0))

    def test_one_epoch_one_run_and_stop(self):
        rclpy.init()
        self.addCleanup(rclpy.try_shutdown)
        runner=TrialRunner(parameter_overrides=[
            Parameter("multi_preset",value="all"),Parameter("require_peers",value=False)])
        self.addCleanup(runner.destroy_node)
        runner.drive_fault=runner.central_fault=False
        runner.mode=Mock()
        runner.status=Mock()
        runner.chunks=Mock()
        runner.twist=(0.,0.,0.)
        runner.wheels=(0.,0.,0.)
        for k in range(int(runner.plan.deadline*50)+100):
            us=1000000+20000*k
            t=0 if runner.start is None else (us-runner.start)*1e-6
            ref=runner.plan.sample(t)
            runner.pose=ref.position,0.
            runner.drive_us=us
            runner.pad_at=time.time_ns()
            ns=runner.pose_ns=runner.diag_ns=runner.get_clock().now().nanoseconds
            state=0 if not k else 3 if runner.sent else 2
            runner.update(UInt64MultiArray(data=[us,1,state,0,ns,22]))
            if runner.done:
                break
            runner.status.reset_mock()
            runner.chunks.reset_mock()
        status=json.loads(runner.status.publish.call_args.args[0].data)
        self.assertEqual(status["phase"],"complete",status)
        self.assertEqual(len(status["windows"]),33)
        self.assertEqual(status["round_index"],16)
        self.assertEqual([list(x.args[0].data) for x in runner.mode.publish.call_args_list],
                         [[link.RUN_TRAJ],[link.STOP]])


class OperatorTests(unittest.TestCase):
    def test_one_fresh_options_and_latched_cancellation(self):
        from types import SimpleNamespace as NS
        import sys
        from unittest.mock import patch
        from dsd_ros2 import teleop_node
        e=NS(EV_KEY=1,BTN_START=2,BTN_EAST=3,BTN_TR=4,BTN_TL=5,BTN_WEST=6,
             BTN_NORTH=7,ABS_X=8,ABS_Y=9,ABS_RX=10,ABS_RY=11,ABS_HAT0X=12,
             ABS_HAT0Y=13,EV_SYN=14,SYN_DROPPED=15,EV_ABS=16)
        rclpy.init()
        self.addCleanup(rclpy.try_shutdown)
        for interrupted in ("repeat","stick","circle","disconnect","stale"):
            with self.subTest(event=interrupted), patch.dict(sys.modules,evdev=NS(ecodes=e)), \
                    patch.object(teleop_node,"find_dualsense") as find:
                pad=Mock()
                pad.active_keys.return_value=[]
                pad.read.side_effect=BlockingIOError
                pad.absinfo.return_value=NS(value=127,min=0,max=254)
                find.return_value=pad
                node=teleop_node.Teleop(parameter_overrides=[
                    Parameter("manual",value=False),Parameter("multi_trial",value=True)])
                node.mode=Mock()
                node.pad=Mock()
                try:
                    def state(op, epoch):
                        node.state(UInt64MultiArray(data=[1,epoch,op,0,node.get_clock().now().nanoseconds,33]))
                    def flags():
                        return link.LAYOUT[link.TELEOP_INPUT].unpack(b"".join(node.pad.publish.call_args.args[0].data))[2]
                    state(0,0)
                    node.poll()
                    press=NS(type=e.EV_KEY,code=e.BTN_START,value=1,timestamp=time.time)
                    pad.active_keys.return_value=[e.BTN_START]
                    pad.read.side_effect=[[press],BlockingIOError()]
                    node.poll()
                    self.assertEqual(list(node.mode.publish.call_args.args[0].data),[link.ARM])
                    self.assertFalse(flags() & link.R1)
                    pad.active_keys.return_value=[]
                    pad.read.side_effect=BlockingIOError
                    state(1,1)
                    node.poll()
                    state(2,1)
                    node.poll()
                    self.assertFalse(flags() & link.R1)
                    node.poll()
                    self.assertEqual(flags(),link.CONNECTED|link.NEUTRAL|link.R1)
                    if interrupted=="disconnect":
                        pad.read.side_effect=OSError
                    elif interrupted=="stale":
                        node.multi_seen_at=0
                    else:
                        event={"repeat":press, "circle":NS(type=e.EV_KEY,code=e.BTN_EAST,value=1),
                               "stick":NS(type=e.EV_ABS,code=e.ABS_Y,value=0)}[interrupted]
                        pad.read.side_effect=[[event],BlockingIOError()]
                    node.poll()
                    self.assertTrue(node.multi_stopped)
                    node.poll()
                    self.assertEqual([list(v.args[0].data) for v in node.mode.publish.call_args_list],
                                     [[link.ARM],[link.STOP]])
                finally:
                    node.destroy_node()
