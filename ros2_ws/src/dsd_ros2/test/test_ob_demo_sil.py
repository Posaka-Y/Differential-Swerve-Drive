"""OB demo operation (docs/software/OB_DEMO_HANDOFF.md) end to end in lockstep SIL.

Synthetic DualSense snapshots -> real teleop node -> DDS -> real central bridge ->
host-bin/3 -> CentralRtCore + plant + upper_canonical_core (sil_bridge_cli --stepped).
Homing has no operator action yet, so the test requests it on /cmd/upper_goal directly.
"""

import json
import os
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import rclpy
from diagnostic_msgs.msg import DiagnosticArray
from dsd_ros2 import contract_msgs as cm
from dsd_ros2 import teleop_node as teleop
from dsd_ros2.central_bridge_node import CentralBridge
from nav_msgs.msg import Odometry
from rclpy.executors import SingleThreadedExecutor
from rclpy.parameter import Parameter
from rclpy.time import Time
from std_msgs.msg import Float32MultiArray

E = SimpleNamespace(BTN_START=1, BTN_EAST=2, BTN_TR=3, BTN_TL=4, BTN_WEST=5, BTN_NORTH=13,
                    ABS_X=6, ABS_Y=7, ABS_RX=8, ABS_RY=9, EV_KEY=10, ABS_HAT0X=11, ABS_HAT0Y=12)
OFF, STARTING, READY, RUNNING, STOPPING = range(5)
STOP_REQUESTED, INPUT_LOST = 1, 2


def upper_state(msg):
    """dsd_msgs/UpperState, or its JSON String fallback without dsd_msgs."""
    return msg if hasattr(msg, "z_m") else SimpleNamespace(**json.loads(msg.data))


class Pad:
    """evdev-like gamepad. Axis value 0 is full up/left, 255 full down/right."""

    def __init__(self):
        self.keys, self.axes = set(), {}
        self.unplugged = False

    def active_keys(self):
        if self.unplugged:
            self.unplugged = False
            raise OSError("unplugged")
        return list(self.keys)

    def read(self):
        raise BlockingIOError

    def absinfo(self, code):
        return SimpleNamespace(value=self.axes.get(code, 128), min=0, max=255)

    def close(self):
        pass


class Clock:
    """Teleop freshness runs on the SIL timeline, not on wall time."""

    def __init__(self):
        self.ns = 0

    def now(self):
        return Time(nanoseconds=self.ns)


class ObDemoSil(unittest.TestCase):
    def setUp(self):
        os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"] = "LOCALHOST"
        rclpy.init(domain_id=96)
        self.addCleanup(rclpy.try_shutdown)
        self.enterContext(patch.dict(sys.modules, evdev=SimpleNamespace(ecodes=E)))
        self.pad = Pad()
        self.enterContext(patch.object(teleop, "find_dualsense", return_value=self.pad))
        self.bridge = CentralBridge(parameter_overrides=[Parameter("stepped", value=True)])
        self.teleop = teleop.Teleop()
        self.teleop.timer.cancel()  # polled once per 20 ms of SIL time below
        self.clock = Clock()
        self.teleop.get_clock = lambda: self.clock
        self.probe = rclpy.create_node("ob_probe")
        self.executor = SingleThreadedExecutor()
        for node in (self.bridge, self.teleop, self.probe):
            self.addCleanup(node.destroy_node)
            self.executor.add_node(node)
        self.addCleanup(self.executor.shutdown)
        self.odom, self.diag, self.upper = [], [], []
        self.probe.create_subscription(Odometry, "/odom", self.on_odom, 50)
        self.probe.create_subscription(DiagnosticArray, "/diagnostics", self.diag.append, 50)
        self.probe.create_subscription(cm.upper_state_ros_type(), "/state/upper",
                                       lambda m: self.upper.append(upper_state(m)), 50)
        self.home = self.probe.create_publisher(Float32MultiArray, "/cmd/upper_goal", 1)
        self.ticks = 0
        self.until(lambda: all(p.get_subscription_count() for p in self.wired()))

    def wired(self):
        return (self.bridge.odom, self.bridge.state, self.bridge.joints, self.bridge.upper_state_pub,
                self.teleop.pad, self.teleop.mode, self.teleop.goal, self.home)

    def on_odom(self, msg):
        self.odom.append(msg)
        self.clock.ns = Time.from_msg(msg.header.stamp).nanoseconds

    def until(self, done, what="condition"):
        deadline = time.monotonic() + 3
        while not done():
            if time.monotonic() > deadline:
                self.fail(f"DDS timeout waiting for {what}; state={self.state()}")
            self.executor.spin_once(timeout_sec=0.002)

    def drain(self):
        for _ in range(4):
            self.executor.spin_once(timeout_sec=0.001)

    def state(self):
        states = [{f.key: f.value for f in m.status[0].values} for m in self.diag]
        return (int(states[-1]["op_state"]), int(states[-1]["op_reason"])) if states else (None, None)

    def step(self, seconds, poll=True, homing=False):
        """Advance SIL time by 10 ms steps, polling the DualSense every 20 ms."""
        for _ in range(round(seconds / 0.01)):
            if poll and self.ticks % 2 == 0:
                before = self.bridge.seq
                self.teleop.poll()
                self.until(lambda b=before: self.bridge.seq != b, "teleop sample")
            if homing and self.ticks % 2 == 0:
                before = self.bridge.seq
                self.home.publish(Float32MultiArray(data=[0.0, 0.0, 0.0, 0.0, 1.0]))
                self.until(lambda b=before: self.bridge.seq != b, "homing goal")
            self.drain()  # RUN_TELEOP from the teleop /central/state callback
            n = len(self.odom)
            self.bridge.synchronize()
            self.until(lambda n=n: len(self.odom) > n, "odom")
            self.drain()
            self.ticks += 1

    def press(self, *keys, **axes):
        self.pad.keys = set(keys)
        self.pad.axes = {getattr(E, k): v for k, v in axes.items()}

    def x(self):
        return self.odom[-1].pose.pose.position.x

    def still(self):
        """Same band as the teleop and central upper-body stationary checks."""
        v = self.odom[-1].twist.twist
        return abs(complex(v.linear.x, v.linear.y)) < 0.01 and abs(v.angular.z) < 0.02

    def test_led_christmas_off_on_off_without_motion_input(self):
        def check(enabled):
            fields = {v.key: v.value for v in self.diag[-1].status[0].values}
            for key, value in dict(op_state=OFF, motor_en=0, led_fresh=1, led_display=15,
                                   led_requested=int(enabled), led_theme=int(enabled),
                                   led_rejects=0).items():
                self.assertEqual(fields[key], str(value), key)

        self.step(0.5, poll=False)
        check(False)
        self.assertEqual(self.bridge.led_seq, 0)
        for enabled in (True, False):
            result, = self.bridge.set_parameters([Parameter("led_christmas", value=enabled)])
            self.assertTrue(result.successful)
            self.step(1.5 if enabled else 0.5, poll=False)
            check(enabled)
        self.assertEqual(self.bridge.sample, 0)
        self.assertEqual(self.bridge.req, 0)

    def test_ob_sequence(self):
        self.press()
        self.step(0.2)
        self.assertEqual(self.state()[0], OFF)

        # Options with all axes neutral starts once; holding it does not restart.
        self.press(E.BTN_START)
        self.step(0.04)
        self.press()
        self.step(0.6)
        self.assertEqual(self.state()[0], READY)

        # R1 from neutral, then left stick up: drive forward.
        self.press(E.BTN_TR)
        self.step(0.1)
        self.press(E.BTN_TR, ABS_Y=0)
        self.step(1.0)
        self.assertEqual(self.state()[0], RUNNING)
        moved = self.x()
        self.assertGreater(moved, 0.1)

        # R1 released: decelerate to a stop in Ready.
        self.press()
        self.step(1.5)
        self.assertEqual(self.state()[0], READY)
        self.assertTrue(self.still())

        # Homing (stand-in for the undecided operator action), base still.
        for _ in range(60):
            self.step(0.2, homing=True)
            if self.upper and self.upper[-1].homed:
                break
        self.assertTrue(self.upper[-1].homed, "upper did not home in SIL")
        self.press()
        self.step(0.1)

        # L1 while stationary. Near the Z floor the Z-R guard keeps R stowed.
        z0, r0 = self.upper[-1].z_m, self.upper[-1].r_m
        self.press(E.BTN_TL)
        self.step(0.1)
        self.press(E.BTN_TL, ABS_RY=0)
        self.step(0.3)
        self.assertAlmostEqual(self.upper[-1].r_m, r0, places=4)
        self.assertTrue(self.upper[-1].guard_active)
        # Left stick up raises Z above the clearance plane, then the right stick moves R.
        self.press(E.BTN_TL, ABS_Y=0)
        self.step(3.6)
        self.assertGreater(self.upper[-1].z_m, z0 + 0.15)
        self.press(E.BTN_TL, ABS_RY=0)
        self.step(0.5)
        self.assertGreater(abs(self.upper[-1].r_m - r0), 0.01)
        self.assertFalse(self.upper[-1].guard_active)

        # Square toggles the gripper once per press, even when held.
        grip0 = self.upper[-1].gripper_state
        self.press(E.BTN_TL, E.BTN_WEST)
        self.step(1.0)
        grip1 = self.upper[-1].gripper_state
        self.assertNotEqual(grip1, grip0)
        self.press(E.BTN_TL)
        self.step(0.6)
        self.assertEqual(self.upper[-1].gripper_state, grip1)

        # R1 and a stick under L1 never drive the base.
        x0 = self.x()
        self.press(E.BTN_TL, E.BTN_TR, ABS_Y=0)
        self.step(0.6)
        self.assertEqual(self.state()[0], READY)
        self.assertAlmostEqual(self.x(), x0, places=3)

        # L1 released with the stick still pushed: no drive until the sticks return to neutral.
        self.press(E.BTN_TR, ABS_RY=0, ABS_Y=0)
        self.step(0.6)
        self.assertAlmostEqual(self.x(), x0, places=3)
        self.press(E.BTN_TR)
        self.step(0.1)
        self.press(E.BTN_TR, ABS_Y=0)
        self.step(0.6)
        self.assertEqual(self.state()[0], RUNNING)
        self.assertGreater(self.x(), x0 + 0.02)
        # While driving the homed upper body holds its pose: origin kept, no guard, no drift.
        held = self.upper[-1]
        self.assertTrue(held.homed)
        self.step(0.3)
        self.assertAlmostEqual(self.upper[-1].z_m, held.z_m, places=4)
        self.assertAlmostEqual(self.upper[-1].r_m, held.r_m, places=4)

        # Release R1, stop, and L1 again: the upper body works without homing again.
        self.press()
        self.step(1.5)
        z1 = self.upper[-1].z_m
        self.press(E.BTN_TL)
        self.step(0.2)
        self.press(E.BTN_TL, ABS_Y=255)
        self.step(0.4)
        self.assertLess(self.upper[-1].z_m, z1 - 0.005)
        self.press()
        self.step(0.3)
        self.press(E.BTN_TR)
        self.step(0.3)
        self.press(E.BTN_TR, ABS_Y=0)
        self.step(0.3)
        self.assertEqual(self.state()[0], RUNNING)

        # Circle stops everything.
        self.press(E.BTN_TR, E.BTN_EAST, ABS_Y=0)
        self.step(0.1)
        self.press()
        self.step(1.5)
        self.assertEqual(self.state(), (OFF, STOP_REQUESTED))

        # A new Options press restarts; a 150 ms input gap while driving stops.
        self.press(E.BTN_START)
        self.step(0.04)
        self.press()
        self.step(0.6)
        self.assertEqual(self.state()[0], READY)
        self.press(E.BTN_TR)
        self.step(0.1)
        self.press(E.BTN_TR, ABS_Y=0)
        self.step(0.4)
        self.assertEqual(self.state()[0], RUNNING)
        self.step(2.0, poll=False)
        self.assertEqual(self.state(), (OFF, INPUT_LOST))

        # Unplug, then reconnect with Options already held: no restart until released and pressed again.
        self.press(E.BTN_START)
        self.pad.unplugged = True
        self.step(0.02)
        self.teleop.next_probe = 0.0
        self.step(0.6)
        self.assertEqual(self.state()[0], OFF)
        # A fresh neutral release in Off re-arms the edge on this connection.
        self.press()
        self.step(0.1)
        self.assertEqual(self.state()[0], OFF)
        self.press(E.BTN_START)
        self.step(0.04)
        self.press()
        self.step(0.6)
        self.assertEqual(self.state()[0], READY)


if __name__ == "__main__":
    unittest.main()


def test_rotation_start_one_write():
    from tools.link import dsd_link as link
    bridge = SimpleNamespace(ob_mode="rotation", ob_ready=True, valid=True,
                             seq=65535, sample=7, req=2, writer=Mock())
    bridge.writer.write.side_effect = len
    data = link.LAYOUT[link.TELEOP_INPUT].pack(
        7, 0, link.CONNECTED | link.NEUTRAL | link.OPTIONS, 0, 0, 0)
    CentralBridge.send_rotation_arm(bridge, data)
    bridge.writer.write.assert_called_once()
    wire = bridge.writer.write.call_args.args[0]
    assert len(wire) == 49
    first, second = link.Decoder().feed(wire)
    assert (first.type, first.seq, first.payload) == (link.TELEOP_INPUT, 0, data)
    assert (second.type, second.seq) == (link.MODE_REQ, 1)
    assert link.LAYOUT[link.MODE_REQ].unpack(second.payload) == (link.ARM, 3)
    bridge.writer.write.side_effect = lambda _: 32
    with unittest.TestCase().assertRaises(RuntimeError):
        CentralBridge.send_rotation_arm(bridge, data)
    assert bridge.writer.write.call_count == 2
