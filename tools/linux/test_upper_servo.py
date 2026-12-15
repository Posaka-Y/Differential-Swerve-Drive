"""Host interlocks, no access to a controller, serial device or bus."""

import unittest
from unittest.mock import Mock, patch

import upper_servo as s


class ServoTests(unittest.TestCase):
    def test_held_button_is_not_start(self):
        pad = Mock()
        pad.sample.side_effect = [
            (True, True),
            (False, False),
            (True, True),
            (True, False),
            (True, True),
        ]
        guard = Mock()
        with patch.object(s.time, "sleep"):
            s.wait_press(guard, pad)
        self.assertEqual(pad.sample.call_count, 5)

    def test_power_and_estop(self):
        for changed in [b'"motor_en":1', b'"estop_n":1', b'"usb_fault_n":0', b'"port":"both"']:
            link = Mock(in_waiting=64)
            link.read.return_value = (
                b'{"monitor":2,"port":"idle","motor_en":0,"usb_fault_n":1,"estop_n":0,'
                + changed
                + b"}\n"
            )
            with self.assertRaises(RuntimeError):
                s.Interlock(link)

    def test_only_stop_can_bypass_bad_link(self):
        tool = Mock(uid=bytes(12))
        tool.guard.check.side_effect = RuntimeError("offline")
        with self.assertRaises(RuntimeError):
            s.send(tool, b"SGO!", 2, 3)
        with self.assertRaises(ValueError):
            s.send(tool, b"DMRD", 2, 3)
        tool.bus.send.assert_not_called()
        s.send(tool, b"SOFF", 2, 0)
        self.assertEqual(tool.bus.send.call_count, 1)

    @patch("upper_servo.event")
    def test_refuse_active_motor_bus(self, log):
        tool = Mock()
        tool.query.side_effect = [(0, 1, 0, 0, 0), (0, 0, 0, 0, 0)]
        with self.assertRaises(RuntimeError):
            s.interlocks(tool)
        tool.query.side_effect = [(0, 0, 0, 0, (4 | 32) << 16), (0, 0, 0, 0, 0)]
        s.interlocks(tool)
        log.assert_called_once_with(
            "inputs", ms=0, motor_frames=0, z_lower=True, z_upper=False, r_retract=True, r_extend=False
        )

    @patch("upper_servo.interlocks")
    @patch("upper_servo.observe", return_value={"state": "idle"})
    @patch("upper_servo.wait_press")
    @patch("upper_servo.query", return_value=(55, 1, 1, 0, 0))
    @patch("upper_servo.event")
    def test_cancel_or_input_loss_after_start(self, *_):
        tool = Mock(uid=bytes(12))
        pad = Mock()
        pad.sample.side_effect = [(True, False), OSError("disconnect")]
        with self.assertRaises(OSError):
            s.run(tool, pad, "center")
        self.assertEqual([c.args[0][:4] for c in tool.bus.send.call_args_list], [b"SGO!", b"SOFF"])
