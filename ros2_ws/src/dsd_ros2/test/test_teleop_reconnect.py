"""Drive the real ROS node callbacks with synthetic evdev snapshots and clock."""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import rclpy
from rclpy.parameter import Parameter
from std_msgs.msg import UInt64MultiArray

from dsd_ros2 import teleop_node as teleop
from tools.link import dsd_link as link

E = SimpleNamespace(BTN_START=1, BTN_EAST=2, BTN_TR=3, BTN_TL=4, BTN_WEST=5, BTN_NORTH=13,
                    ABS_X=6, ABS_Y=7, ABS_RX=8, ABS_RY=9, EV_KEY=10, ABS_HAT0X=11, ABS_HAT0Y=12)


def gamepad():
    pad = Mock()
    pad.active_keys.return_value = []
    pad.read.side_effect = BlockingIOError
    pad.absinfo.return_value = SimpleNamespace(value=128, min=0, max=255)
    return pad


class ReconnectTest(unittest.TestCase):
    def setUp(self):
        rclpy.init()
        self.addCleanup(rclpy.try_shutdown)
        self.enterContext(patch.dict(sys.modules, evdev=SimpleNamespace(ecodes=E)))
        self.clock = self.enterContext(patch.object(teleop, "monotonic", return_value=0.0))
        self.find = self.enterContext(patch.object(teleop, "find_dualsense", return_value=None))

    def start(self):
        node = teleop.Teleop()
        self.addCleanup(node.destroy_node)
        node.mode = Mock()
        node.pad = Mock()
        node.goal = Mock()
        self.node = node

    def sample(self):
        data = b"".join(self.node.pad.publish.call_args.args[0].data)
        seq, age, flags, *axes = link.LAYOUT[link.TELEOP_INPUT].unpack(data)
        self.assertEqual(age, 0)
        return seq, flags, axes

    def modes(self):
        return [call.args[0].data[0] for call in self.node.mode.publish.call_args_list]

    def test_wait_connect_disconnect_and_rearm(self):
        first, second = gamepad(), gamepad()
        self.find.side_effect = [None, OSError("enumeration"), first, second]
        self.start()
        node = self.node
        self.assertTrue(node.allow_wait)
        self.assertFalse(node.requested)
        self.clock.return_value = 0.99
        node.poll()
        self.assertEqual(self.find.call_count, 1)
        self.clock.return_value = 1.0
        node.poll()
        self.assertEqual(self.modes(), [link.STOP])
        self.assertEqual(self.sample(), (2, link.NEUTRAL, [0.0] * 3))

        self.clock.return_value = 2.0
        node.poll()
        self.assertEqual(self.sample()[1], link.NEUTRAL | link.CONNECTED)
        first.active_keys.return_value = [E.BTN_START]
        node.poll()
        self.assertEqual(self.modes(), [link.STOP, link.ARM])
        self.assertTrue(node.requested)

        first.active_keys.side_effect = OSError("unplug")
        first.close.side_effect = OSError("already gone")
        node.poll()
        first.close.assert_called_once()
        self.assertIsNone(node.device)
        self.assertFalse(node.timer.is_canceled())
        self.assertEqual(self.sample(), (5, link.NEUTRAL, [0.0] * 3))
        self.assertFalse(node.requested)
        armed = UInt64MultiArray(data=[0, 0, 2])
        node.state(armed)  # Late response to the old ARM must not start a run.
        node.poll()
        self.assertEqual(self.find.call_count, 3)
        self.clock.return_value = 3.0
        for keys, value in [
            ([E.BTN_START], 128), ([E.BTN_START], 128),
            ([E.BTN_TR], 128), ([E.BTN_TR], 255), ([E.BTN_START], 128),
            ([99], 128), ([E.BTN_START], 128),  # unmapped key is still a button
            ([], 255), ([E.BTN_START], 128),  # no neutral release
            ([], 128), ([E.BTN_START, E.BTN_TR], 128), ([E.BTN_START], 128),
            ([], 128), ([E.BTN_START], 255), ([E.BTN_START], 128),
            ([], 128),
        ]:
            second.active_keys.return_value = keys
            second.absinfo.return_value.value = value
            node.poll()
            self.assertFalse(self.sample()[1] & link.R1)
            self.assertEqual(self.sample()[2], [0.0] * 3)
            self.assertEqual(self.modes(), [link.STOP, link.ARM, link.STOP])
        node.goal.publish.assert_not_called()
        second.active_keys.return_value = [E.BTN_START]
        node.poll()
        node.poll()
        self.assertEqual(self.modes(), [link.STOP, link.ARM, link.STOP, link.ARM])
        node.state(armed)
        node.state(armed)
        self.assertEqual(self.modes().count(link.RUN_TELEOP), 1)

    def test_connected_start_and_axis_failure(self):
        pad = self.find.return_value = gamepad()
        pad.active_keys.return_value = [E.BTN_START]
        self.start()
        self.node.poll()
        self.assertEqual(self.modes(), [])
        pad.absinfo.side_effect = OSError("unplug")
        self.node.poll()
        self.assertEqual(self.modes(), [link.STOP])
        pad.close.assert_called_once()

    def test_dpad_must_also_be_released(self):
        pad = self.find.return_value = gamepad()
        self.start()
        pad.absinfo.side_effect = lambda code: SimpleNamespace(value=int(code == E.ABS_HAT0X), min=-1, max=1)
        self.node.poll()
        pad.absinfo.side_effect = None
        pad.active_keys.return_value = [E.BTN_START]
        self.node.poll()
        self.assertEqual(self.modes(), [])
        pad.active_keys.return_value = []
        self.node.poll()
        pad.active_keys.return_value = [E.BTN_START]
        self.node.poll()
        self.assertEqual(self.modes(), [link.ARM])

    def test_wait_disabled(self):
        with self.assertRaisesRegex(RuntimeError, "DualSense unavailable"):
            teleop.Teleop(parameter_overrides=[Parameter("allow_wait_for_device", value=False)])


if __name__ == "__main__":
    unittest.main()
