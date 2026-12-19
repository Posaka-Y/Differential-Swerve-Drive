import math
import unittest
from unittest.mock import patch

from tools import dev_drive as dev
from tools.link import dsd_link as link


class Chassis(unittest.TestCase):
    def test_messages(self):
        self.assertIn("中立でOptions", dev.message((0, 0, 0, 0), 7, True))
        self.assertNotIn("Options", dev.message((3, 0, 1, 0), 15, True))
        self.assertIn("応答待ち", dev.message(None, None, False))

    def test_speed(self):
        for speed in (.3, .8, 2):
            for axes in ((1, 1, -1), (1, 0, 0), (-.4, .9, .8), (0, 0, 1)):
                x, y, w = dev.velocity(axes, speed)
                for unit in dev.DRIVE["modules"]:
                    self.assertLessEqual(math.hypot(x-w*unit["y_m"], y+w*unit["x_m"]), speed+1e-7)

    def test_parallel_and_spin(self):
        s = dev.Session(.3)
        s.status = [0] * 7
        self.assertEqual(s.select_axes(0, (1, 0, .12)), (1, 0, 0))
        self.assertEqual(s.select_axes(20, (.2, 0, 1)), (0, 0, 0))
        self.assertEqual(s.select_axes(160, (.2, 0, 1)), (0, 0, 0))
        s.status[5] = 16
        self.assertEqual(s.select_axes(180, (.2, 0, 1)), (0, 0, 0))
        s.status[5] = 0
        self.assertEqual(s.select_axes(200, (.2, 0, 1)), (0, 0, 1))
        self.assertEqual(s.select_axes(220, (1, 0, 0)), (0, 0, 0))
        self.assertEqual(s.select_axes(380, (1, 0, 0)), (1, 0, 0))
        self.assertEqual(dev.velocity((1, 0, 0), .3), (.3, 0, 0))
        self.assertAlmostEqual(dev.velocity((-1, 1, 0), .3)[1], -.3)
        self.assertAlmostEqual(dev.velocity((1, -.5, 0), .3)[1], -.3 / math.sqrt(2))

    def test_pad_mapping(self):
        from types import SimpleNamespace
        e = SimpleNamespace(ABS_X=0, ABS_Y=1, ABS_RX=3, ABS_RY=4, BTN_START=315,
                            BTN_TR=311, BTN_EAST=305)
        raw = {0:127, 1:0, 3:127, 4:128}
        def read():
            raise BlockingIOError
        pad = SimpleNamespace(read=read, active_keys=lambda:[311],
                              absinfo=lambda n: SimpleNamespace(min=0, max=255, value=raw[n]))
        with patch.dict("sys.modules", evdev=SimpleNamespace(ecodes=e)):
            self.assertEqual(dev.controls(pad), (False, True, False, (0, 0, 0)))
            for axis, idx in ((4, 0), (0, 1), (3, 2)):
                for val, sign in ((0, 1), (255, -1)):
                    raw[axis] = val
                    self.assertEqual(dev.controls(pad)[3],
                                     tuple(sign if i == idx else 0 for i in range(3)))
                raw[axis] = 128

    def test_cli(self):
        with patch.object(dev, "run") as run:
            dev.main([])
            self.assertEqual(run.call_args.args[0].speed, .3)
            dev.main(["--speed", ".8"])
            self.assertEqual(run.call_args.args[0].speed, .8)

    def test_inspection_and_stale_keys(self):
        s = dev.Session(.3)
        send = lambda opt: (opt, False, False, (0, 0, 0))
        self.assertEqual(link.decode(s.poll(0, send(False))).type, link.HELLO)
        flags = []
        for t in range(20, 3101, 20):
            if t == 20:
                s.receive(t, link.encode(link.HELLO, 1, link.LAYOUT[link.HELLO].pack(
                    1, 123, dev.CONSTANTS_HASH, 1, 0)))
            s.receive(t, link.encode(link.STATE_FAST, 2, bytes(link.LAYOUT[link.STATE_FAST].size)))
            frame = s.poll(t, send(2900 <= t < 3060 or t == 3080))
            if frame:
                value = link.LAYOUT[link.TELEOP_INPUT].unpack(link.decode(frame).payload)
                if value[2] & link.OPTIONS:
                    flags.append(t)
                self.assertEqual(value[3:], (0., 0., 0.))
        self.assertEqual(flags, [3080])
        self.assertFalse(s.poll(3120, None))
        self.assertEqual(s.drops, 1)
        self.assertEqual(link.decode(s.poll(3400, send(True))).type, link.HELLO)
