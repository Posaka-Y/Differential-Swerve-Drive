"""Host-only SysID tests. No ROS, USB or real input."""
import contextlib
import io
import json
import math
import struct
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from ros2_ws.src.dsd_ros2.dsd_ros2 import bridge_policy
from tools import sysid_runner as s
from tools.link import dsd_link as link


class Profiles(unittest.TestCase):
    def test_capture_stalled_writer(self):
        # Reproduce 728 rejected reads, then hold the writer for 60 simulated
        # seconds at the bridge timer rate, including all three drive streams.
        write = s.Capture._write
        for count, drops in ((984, 728), (60000, 0)):
            gate = threading.Event()
            with tempfile.TemporaryDirectory() as root, patch.object(
                    s.Capture, "_write", lambda c: (gate.wait(), write(c))):
                folder = Path(root)
                if drops:
                    capture = s.Capture(folder)
                else:
                    bridge = NS()
                    args = NS(preset=s.BENCH, info={}, commands=io.StringIO(), tags=set(), steps=s.plan(s.BENCH))
                    with patch.object(s, "motion_device"), patch.object(s, "run"):
                        s.trial(args, bridge, None, None, io.StringIO(), folder, None)
                    capture = bridge.capture
                capture.binding = (155, 2)

                def packet(ms, unit):
                    if ms == count:
                        payload = struct.pack("<6I", 240, count, count-1, 0, 0, 1)
                    else:
                        payload = struct.pack("<BIHH80s3x", 88, ms, 1, 0xffff if not ms else 0x7fff, b"")
                    raw = struct.pack("<QHB", ms*1000, 0x5e0+unit, len(payload[:64])) + payload[:64]
                    data = link.encode(link.TRACE_CAN, unit, raw)
                    if len(payload) > 64:
                        tail = struct.pack("<QHB", ms*1000, 0x5f0+unit, 32) + payload[1:5] + payload[64:]
                        data += link.encode(link.TRACE_CAN, unit, tail)
                    return data

                try:
                    for ms in range(count):
                        data = (b"".join(packet(ms, u) for u in range(1, 4)) if ms % 5 == 0
                                else link.encode(link.TRACE_STATUS, 1, bytes(link.LAYOUT[link.TRACE_STATUS].size)))
                        capture.feed(data, ms*1000000)
                    if not drops:
                        capture.feed(b"".join(packet(count, u) for u in range(1, 4)), count*1000000)
                finally:
                    gate.set()
                    with self.assertRaises(RuntimeError) if drops else contextlib.nullcontext():
                        capture.close()
                self.assertEqual(capture.dropped, drops)
                if drops:
                    self.assertEqual(capture.first_drop_ns, 256000000)
                    continue
                decoder = link.Decoder()
                info = s.summarize(item for _, raw in s.indexed(folder)
                                   for frame in decoder.feed(raw) for item in s.records(frame))
                self.assertEqual(decoder.drops, 0)
                for drive in info["drives"]:
                    self.assertEqual(drive["records"], count)
                    self.assertTrue(drive["continuous"])

    def test_shapes(self):
        bench = s.plan(s.BENCH)
        self.assertEqual([x["rpm"] for x in bench if x["kind"] == "step"],
                         [30, -30, 60, -60, 120, -120, 240, -240])
        self.assertEqual([x["deg"] for x in bench[:4]], [0, 90, -90, 0])
        for ms, rpm in ((32400, 0), (33400, 120), (34400, 240), (36400, 0), (38400, -240), (40400, 0)):
            _, vx, vy, omega = s.demand(bench, ms)
            self.assertEqual(omega, 0)
            self.assertAlmostEqual(vx, rpm * math.pi*.065 / 60)
            self.assertEqual(vy, 0)
        self.assertIsNone(s.demand(bench, 41200))

    def test_ground_and_deadband(self):
        steps = s.plan(s.GROUND)
        for i, angle in enumerate((0, 5, -5, 15, -15, 45, -45, 90, -90, 0)):
            _, x, y, omega = s.demand(steps, i*3000)
            self.assertEqual(omega, 0)
            self.assertAlmostEqual(angle, math.degrees(math.atan2(y, x)))
            self.assertGreater(math.hypot(x, y), .001)
            self.assertAlmostEqual(math.hypot(x, y), .0011)
            self.assertEqual(s.demand(steps, i*3000+2000)[1:], (0, 0, 0))
        self.assertIsNone(s.demand(steps, 30000))

    def test_spin(self):
        steps = s.plan(s.SPIN)
        for start, sign in ((1000, 1), (9783, -1)):
            samples = [s.demand(steps, start+i+.5)[1:] for i in range(6783)]
            self.assertTrue(all(x == y == 0 and 0 <= w*sign <= 1 for x, y, w in samples))
            self.assertAlmostEqual(sum(w for _, _, w in samples)/1000, sign*math.tau, delta=.0002)
            for offset, value in ((0, 0), (250, .5), (500, 1), (6533, .5), (6783, 0)):
                self.assertEqual(s.demand(steps, start+offset)[3], sign*value)
        self.assertIsNone(s.demand(steps, 18066))

    def test_linear(self):
        steps = s.plan(s.LINEAR)
        for axis, start in enumerate((0, 9700)):
            self.assertAlmostEqual(s.demand(steps, start)[1+axis], .0011)
            for offset, sign in ((1500, 1), (5600, -1)):
                samples = [s.demand(steps, start+offset+i+.5)[1:] for i in range(4100)]
                self.assertTrue(all(abs(v[1-axis]) < 1e-12 and v[2] == 0 for v in samples))
                self.assertAlmostEqual(sum(v[axis] for v in samples)/1000, sign)
                self.assertAlmostEqual(samples[600][axis], sign*.5)
                self.assertTrue(all(v == (0, 0, 0) for v in samples[2600:]))
        self.assertIsNone(s.demand(steps, 19400))

    def test_dry(self):
        with tempfile.TemporaryDirectory() as root, patch.object(s.ob_demo, "operate_session") as session:
            for preset, duration in ((s.BENCH, 41.2), (s.GROUND, 30), (s.SPIN, 18.066), (s.LINEAR, 19.4)):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(s.main([preset, "--robot-root", root, "--dry-plan"]), 0)
                info = json.loads(out.getvalue())
                self.assertEqual(info["duration_s"], duration)
                self.assertEqual(info["stage"], "bench" if preset == s.BENCH else "ground")
                if preset == s.SPIN:
                    self.assertEqual((info["positive_yaw_rad"], info["negative_yaw_rad"]), (6.283, -6.283))
                if preset == s.LINEAR:
                    self.assertAlmostEqual(info["distance_m"], 4.0033)
            session.assert_not_called()
            self.assertFalse(list(Path(root).iterdir()))

    def test_motion_heartbeat_expires_even_when_keys_are_held(self):
        ecodes = NS(EV_SYN=0, SYN_DROPPED=3, EV_MSC=4, MSC_TIMESTAMP=5)
        sensor = Mock()
        sensor.read.side_effect = [[NS(type=0, code=3), NS(type=4, code=5, timestamp=lambda: 1.)],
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

    def test_polarity_recorded_on_abort_after_restore(self):
        def operate(args, *unused, **kwargs):
            self.assertEqual(args.seconds, 14.)
            args.info.update(polarity_mask=2, polarity_epoch=8)
            raise RuntimeError("R1解放")

        with tempfile.TemporaryDirectory() as root, patch.object(s.ob_demo, "operate_session", operate), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(s.main([s.GROUND, "--robot-root", root]), 1)
            for name in ("plan.json", "result.json"):
                data = json.loads(next(Path(root).rglob(name)).read_text())
                self.assertEqual((data["polarity_mask"], data["polarity_epoch"]), (2, 8))
            self.assertIn('"polarity_mask": 2', output.getvalue())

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
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"cache.json"
        cache = patch.object(s.polarity_probe, "DEFAULT_CACHE", str(self.path))
        cache.start()
        self.addCleanup(cache.stop)
        self.cache = dict(verified=True, central_boot_id=3, mask=2, host_boot_id=s.polarity_probe.host_boot(),
                          fingerprint=s.polarity_probe.fingerprint(), provenance=s.polarity_probe.PROVENANCE)
        self.path.write_text(json.dumps(self.cache))

    def exercise(self, fault, preset=s.GROUND, reject=None):
        sent = []
        clock = NS(t=1.)
        bridge = NS(ob_mode="rotation", boot=3, epoch=7, sample=0, build_id=0x7f64ec67, valid=True, fast_us=1,
                    capture=NS(error=None, dropped=0, binding=(3, 8)), decoder=NS(drops=0),
                    telemetry=NS(trace_status=(1, 0, 0, 0, 0, 3, 0)), last_state=(0, 0, 0),
                    sync=NS(central_us=lambda ns: ns//1000), rotation_status=None)
        requests = []
        info = {}
        def send(kind, data):
            if kind == link.POLARITY_SET:
                request = link.LAYOUT[kind].unpack(data)
                self.assertEqual(request, (3, 8, bridge.fast_us, self.cache["mask"]))
                self.assertEqual(bridge.pending_polarity, request)
                self.assertEqual(sent[-1][2:], (s.ZERO, 0, 0, 0))
                self.assertNotIn(link.RUN_TELEOP, sent)
                self.assertGreaterEqual(clock.t, 1.16)
                requests.append(request)
                return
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
            if requests and fault != "no_ack":
                bridge.pending_polarity = None
            if bridge.epoch == 8:
                bridge.last_state = (3 if active() else 2, 1, 0)
        def active():
            return any(isinstance(t, tuple) and any(t[3:]) for t in sent)
        def snapshot():
            return dict(central=dict(boot_id=3, control_epoch=bridge.epoch, op_state=bridge.last_state[0]),
                        drive=dict(stamp_ns=1 if fault == "frozen" else round(clock.t*1e9)),
                        wheels=[dict(wheel_rad_s=int(i == 1 and fault == "rolling")) for i in range(3)],
                        power=dict(fresh=True, can_drops=7 + int(active() and fault == "can"), usb_drops=3))
        def pad(*args, **kwargs):
            if active() and fault == "disconnect":
                raise OSError("disconnect")
            return dict(options=bridge.sample == 1, r1=(link.RUN_TELEOP in sent or fault == "early" and bridge.sample >= 3) and not (active() and fault == "release"),
                        cancel=active() and fault in ("circle", "stick"), cancel_reason=fault or "")
        def readings(*args, **kwargs):
            if active() and fault == "drive":
                raise RuntimeError("drive")
            return dict(motor_en="0", polarity_mask=str(self.cache["mask"] if requests and fault != "mask" else 0),
                        polarity_epoch="8" if requests and fault != "epoch" else "7"), (1, 2, 3, 4)
        def stop(*args):
            bridge.send_mode(link.STOP)
        with patch.multiple(s, time=NS(monotonic=lambda: clock.t, monotonic_ns=lambda: round(clock.t*1e9)),
                            buttons=pad, heartbeat=lambda *_: clock.t, drain_executor=tick,
                            readings=readings, trial_baseline=lambda _: (1, 2, 3, 4),
                            stop_and_verify=stop), contextlib.redirect_stdout(io.StringIO()):
            with (self.assertRaisesRegex(RuntimeError, reject) if reject else
                  self.assertRaises((RuntimeError, OSError)) if fault else contextlib.nullcontext()):
                s.run(s.plan(preset), bridge, NS(store=NS(snapshot=snapshot)), None,
                      io.StringIO(), io.StringIO(), None, None, preset=preset, info=info)
        self.assertEqual(sent.count(link.ARM), 1)
        self.assertEqual(sent.count(link.RUN_TELEOP), 0 if reject else 1)
        self.assertEqual(sent[-1], link.STOP)
        self.assertEqual(sent[-2][2:], (s.ZERO | link.CIRCLE, 0, 0, 0))
        moving = [t for t in sent if isinstance(t, tuple) and any(t[3:])]
        if reject:
            self.assertFalse(moving)
            self.assertFalse(info)
            self.assertEqual(len(requests), int(fault in ("mask", "epoch", "no_ack")))
            return
        if self.path.exists():
            self.assertEqual(len(requests), 1)
            self.assertEqual(info, dict(polarity_mask=self.cache["mask"], polarity_epoch=8))
        else:
            self.assertFalse(requests)
        self.assertTrue(moving)
        self.assertTrue(all(t[2] == link.CONNECTED | link.R1 for t in moving))
        if fault:
            self.assertEqual(sent[-3], moving[0])
            self.assertEqual(len(moving), 1)
        elif preset == s.SPIN:
            self.assertEqual({min(t[5] for t in moving), max(t[5] for t in moving)}, {-1., 1.})
        elif preset == s.LINEAR:
            for axis in (3, 4):
                self.assertEqual({min(t[axis] for t in moving), max(t[axis] for t in moving)}, {-.5, .5})

    def test_cache_required(self):
        self.path.unlink()
        for preset in (s.GROUND, s.SPIN, s.LINEAR):
            self.exercise(None, preset, "読込失敗")
        self.exercise(None, s.BENCH)
        for change, reason in ((dict(verified=1), "未検証"), (dict(central_boot_id=4), "central_boot_id"),
                               (dict(host_boot_id="old"), "無効"), (dict(mask=8), "無効"),
                               (dict(fingerprint="old"), "無効")):
            self.path.write_text(json.dumps(self.cache | change))
            self.exercise(None, reject=reason)

    def test_ready_gate(self):
        for fault, reason in (("rolling", "静止"), ("frozen", "静止"), ("early", "早期R1"),
                              ("no_ack", "ACK"), ("mask", "ACK"), ("epoch", "ACK")):
            with self.subTest(fault=fault):
                self.exercise(fault, reject=reason)
        self.exercise(None, s.BENCH)
        self.cache["mask"] = 0
        self.path.write_text(json.dumps(self.cache))
        self.exercise("epoch", reject="ACK")
        self.exercise(None)

    def test_rotation_policy(self):
        b = bridge_policy.BridgePolicy()
        b.configure_policy("auto_exclusive")
        b.ob_mode, b.ob_ready, b.valid = "rotation", True, True
        b.bind(3, 8)
        b.observe_state(100, 2, 1, 0)
        b.pending_polarity = (3, 8, 100, 2)
        data = link.LAYOUT[link.POLARITY_SET].pack(*b.pending_polarity)
        with patch.object(bridge_policy, "load_cache", return_value=2):
            self.assertFalse(b.allows(link.POLARITY_SET, data))
            b.sysid = True
            self.assertTrue(b.allows(link.POLARITY_SET, data))
            self.assertFalse(b.allows(link.POLARITY_SET, data[:-1]+b"\x01"))
            self.assertTrue(b.acknowledge(b.pending_polarity))
            self.assertFalse(b.allows(link.POLARITY_SET, data))
            self.assertEqual((b.polarity_mask, b.polarity_epoch), (2, 8))

    def test_new_ground_sessions(self):
        for preset in (s.SPIN, s.LINEAR):
            for fault in (None, "release", "circle"):
                with self.subTest(preset=preset, fault=fault):
                    self.exercise(fault, preset)

    def test_session(self):
        for fault in (None, "release", "circle", "stick", "drive", "disconnect", "can"):
            with self.subTest(fault=fault):
                self.exercise(fault)
