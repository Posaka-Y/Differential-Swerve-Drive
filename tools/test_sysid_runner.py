"""Host-only SysID tests. No ROS, USB or real input."""
import contextlib
import io
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from tools import sysid_runner as s
from tools.link import dsd_link as link


class Profiles(unittest.TestCase):
    def test_shapes(self):
        bench = s.plan(s.BENCH)
        self.assertEqual([x["rpm"] for x in bench if x["kind"] == "step"],
                         [30, -30, 60, -60, 120, -120, 240, -240])
        self.assertEqual([x["deg"] for x in bench[:4]], [0, 90, -90, 0])
        for ms, rpm in ((32400, 0), (33400, 120), (34400, 240), (36400, 0), (38400, -240), (40400, 0)):
            _, vx, vy = s.demand(bench, ms)
            self.assertAlmostEqual(vx, rpm * math.pi*.065 / 60)
            self.assertEqual(vy, 0)
        self.assertIsNone(s.demand(bench, 41200))

    def test_ground_and_deadband(self):
        steps = s.plan(s.GROUND)
        for i, angle in enumerate((0, 5, -5, 15, -15, 45, -45, 90, -90, 0)):
            _, x, y = s.demand(steps, i*3000)
            self.assertAlmostEqual(angle, math.degrees(math.atan2(y, x)))
            self.assertGreater(math.hypot(x, y), .001)
            self.assertAlmostEqual(math.hypot(x, y), .0011)
            self.assertEqual(s.demand(steps, i*3000+2000)[1:], (0, 0))
        self.assertIsNone(s.demand(steps, 30000))

    def test_dry(self):
        with tempfile.TemporaryDirectory() as root, patch.object(s.ob_demo, "operate_session") as session:
            for preset, duration in ((s.BENCH, 41.2), (s.GROUND, 30)):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(s.main([preset, "--robot-root", root, "--dry-plan"]), 0)
                self.assertEqual(json.loads(out.getvalue())["duration_s"], duration)
            session.assert_not_called()
            self.assertFalse(list(Path(root).iterdir()))

    def test_motion_heartbeat_expires_even_when_keys_are_held(self):
        ecodes = NS(EV_SYN=0, SYN_DROPPED=3, EV_MSC=4, MSC_TIMESTAMP=5)
        sensor = Mock()
        sensor.read.side_effect = [[NS(type=4, code=5, timestamp=lambda: 1.)],
                                   BlockingIOError(), BlockingIOError()]
        with patch.dict("sys.modules", evdev=NS(ecodes=ecodes)), patch.object(s, "time") as clock:
            clock.monotonic.return_value = 1.01
            last = s.heartbeat(sensor, None)
            self.assertEqual(last, 1.)
            clock.monotonic.return_value = 1.151
            with self.assertRaisesRegex(RuntimeError, "途絶"):
                s.heartbeat(sensor, last)

    def test_neutral_only_checks_transient_right_stick_and_circle(self):
        e = NS(EV_SYN=0, SYN_DROPPED=3, EV_KEY=1, EV_ABS=3, BTN_START=5, BTN_TR=6, BTN_EAST=13,
               ABS_X=7, ABS_Y=8, ABS_RX=9, ABS_RY=10, ABS_HAT0X=11, ABS_HAT0Y=12)
        pad = Mock()
        pad.active_keys.return_value = [e.BTN_TR]
        pad.absinfo.return_value = NS(min=0, max=255, value=128)
        with patch.dict("sys.modules", evdev=NS(ecodes=e)):
            for code, value in ((e.ABS_RX, 90), (e.ABS_RY, 90), (e.BTN_EAST, 1), (e.BTN_TR, 0)):
                kind = e.EV_KEY if code in (e.BTN_EAST, e.BTN_TR) else e.EV_ABS
                pad.read.side_effect = [[NS(type=kind, code=code, value=value)], BlockingIOError()]
                self.assertTrue(s.buttons(pad, neutral_only=True)["cancel"])

    def test_summary(self):
        def tx(reason):
            return link.TRACE_TX, link.LAYOUT[link.TRACE_TX].pack(
                1, 2, 270, 10, 310, 0x433, reason, 1, 1, 1, *([0]*7))
        d = bytearray(64)
        d[36:40] = bytes([1, 2, 3, 4])
        d[61] = 8
        can = link.TRACE_CAN, struct.pack("<QHB", 1, 0x5a2, 64)+d
        status = link.TRACE_STATUS, link.LAYOUT[link.TRACE_STATUS].pack(0, 0, 0, 0, 2, 5, 0)
        info = s.summarize([tx(0), tx(3), status, can])
        self.assertEqual(info["tx97_failures"], 1)
        self.assertEqual(info["tx97_max_us"], 310)
        self.assertEqual(info["usb_losses"], [5, 5])
        self.assertEqual(info["drives"][1]["bus"], 8)
        self.assertEqual(info["drives"][1]["tec"], [1, 2])
        self.assertFalse(info["drives"][0]["continuous"])

    def test_preflight_failure(self):
        with tempfile.TemporaryDirectory() as root, patch.object(s.ob_demo, "operate_session", return_value=1) as op, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(s.main([s.BENCH, "--robot-root", root]), 1)
            args, images = op.call_args.args
            self.assertTrue(args.no_upper)
            self.assertEqual(args.stage, "bench")
            self.assertEqual([s.ob_demo.read_image(x).tag for x in images],
                             [0x7f64ec67, 0xdf06af88, 0xe081dc9c])
            self.assertFalse(json.loads(next(Path(root).rglob("result.json")).read_text())["completed"])


class Session(unittest.TestCase):
    def exercise(self, fault):
        sent = []
        clock = NS(t=1.)
        bridge = NS(ob_mode="rotation", boot=3, epoch=7, sample=0, build_id=0x7f64ec67, valid=True, fast_us=1,
                    capture=NS(error=None, dropped=0, binding=(3, 8)), decoder=NS(drops=0),
                    telemetry=NS(trace_status=(1, 0, 0, 0, 0, 3, 0)), last_state=(0, 0, 0),
                    sync=NS(central_us=lambda ns: ns//1000), rotation_status=None)
        def send(kind, data):
            sent.append(link.LAYOUT[kind].unpack(data))
        def arm(data):
            send(link.TELEOP_INPUT, data)
            sent.append(link.ARM)
            bridge.epoch = 8
        bridge.send = send
        bridge.send_rotation_arm = arm
        bridge.send_mode = sent.append
        def tick(_):
            clock.t += .021
            if bridge.epoch == 8:
                bridge.last_state = (3 if active() else 2, 1, 0)
        def active():
            return any(isinstance(t, tuple) and t[3] for t in sent)
        def snapshot():
            return dict(central=dict(boot_id=3, control_epoch=bridge.epoch, op_state=bridge.last_state[0]),
                        power=dict(fresh=True, can_drops=7 + int(active() and fault == "can"), usb_drops=3))
        def pad(*args, **kwargs):
            if active() and fault == "disconnect":
                raise OSError("disconnect")
            return dict(options=bridge.sample == 1, r1=bridge.sample >= 3 and not (active() and fault == "release"),
                        cancel=active() and fault in ("circle", "stick"), cancel_reason=fault or "")
        def readings(*args, **kwargs):
            if active() and fault == "drive":
                raise RuntimeError("drive")
            return dict(motor_en="0"), (1, 2, 3, 4)
        def stop(*args):
            bridge.send_mode(link.STOP)
        with patch.multiple(s, time=NS(monotonic=lambda: clock.t, monotonic_ns=lambda: round(clock.t*1e9)),
                            buttons=pad, heartbeat=lambda *_: clock.t, drain_executor=tick,
                            readings=readings, trial_baseline=lambda _: (1, 2, 3, 4),
                            stop_and_verify=stop), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises((RuntimeError, OSError)) if fault else contextlib.nullcontext():
                s.run(s.plan(s.GROUND), bridge, NS(store=NS(snapshot=snapshot)), None,
                      io.StringIO(), io.StringIO(), None, None)
        self.assertEqual(sent.count(link.ARM), 1)
        self.assertEqual(sent.count(link.RUN_TELEOP), 1)
        self.assertEqual(sent[-1], link.STOP)
        self.assertEqual(sent[-2][2:], (s.ZERO | link.CIRCLE, 0, 0, 0))
        if fault:
            self.assertTrue(sent[-3][3])
            self.assertEqual(sum(bool(t[3]) for t in sent if isinstance(t, tuple)), 1)

    def test_session(self):
        for fault in (None, "release", "circle", "stick", "drive", "disconnect", "can"):
            with self.subTest(fault=fault):
                self.exercise(fault)
