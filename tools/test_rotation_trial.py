"""No devices. Exercise the local operator and the exact host-bin/3 wire shapes."""

import contextlib
import io
import json
import math
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tools import ob_demo
from tools.firmware_v3 import images
from tools.constants.robot_constants import CONSTANTS_HASH
from tools.dsd.telemetry import Telemetry
from tools.link import dsd_link as link
from tools.dsd.inspection import Inspection
from tools.rotation_trial import Operator, WAIT, PREPARE, READY, ALIGN, SPIN, BRAKE, readings, run_trial, stop_and_verify


class RotationTest(unittest.TestCase):
    def test_input_backlog_preserves_stop_release_and_dropped_events(self):
        from tools.rotation_trial import buttons
        e = SimpleNamespace(EV_SYN=0, SYN_DROPPED=3, EV_KEY=1, EV_ABS=3, BTN_START=5, BTN_TR=6,
                            ABS_X=7, ABS_Y=8, ABS_RX=9, ABS_RY=10, ABS_HAT0X=11, ABS_HAT0Y=12)
        pad = Mock()
        pad.active_keys.return_value = []
        pad.absinfo.return_value = SimpleNamespace(min=0, max=255, value=128)
        with patch.dict("sys.modules", evdev=SimpleNamespace(ecodes=e)):
            noise = [SimpleNamespace(type=3, code=e.ABS_Y, value=125)] * 64
            pad.read.side_effect = [noise, noise, BlockingIOError()]
            self.assertFalse(any(buttons(pad).values()))
            for code, value in ((e.BTN_TR, 0), (13, 1)):
                pad.read.side_effect = [noise, [SimpleNamespace(type=e.EV_KEY, code=code, value=value)],
                                        BlockingIOError()]
                self.assertTrue(buttons(pad)["cancel"])
            pad.read.side_effect = [noise, [SimpleNamespace(type=e.EV_SYN, code=e.SYN_DROPPED)]]
            with self.assertRaisesRegex(RuntimeError, "SYN_DROPPED"):
                buttons(pad)
            pad.read.side_effect = [noise] * 8
            with self.assertRaisesRegex(RuntimeError, "滞留"):
                buttons(pad)
            for kind, code, value in ((e.EV_KEY, e.BTN_START, 1), (e.EV_ABS, e.ABS_RX, 20),
                                      (e.EV_ABS, e.ABS_X, 60)):
                pad.read.side_effect = [[SimpleNamespace(type=kind, code=code, value=value)],
                                        BlockingIOError()]
                self.assertTrue(buttons(pad, inspecting=True)["cancel"])
            pad.active_keys.return_value = [e.BTN_TR]
            pad.absinfo.side_effect = lambda code: SimpleNamespace(
                min=0, max=255, value=40 if code == e.ABS_RX else 128)
            for values, cancelled in [((48, 33, 40), False), ((42, 128, 40), True)]:
                pad.read.side_effect = [[SimpleNamespace(type=e.EV_ABS, code=e.ABS_RX, value=x)
                                         for x in values], BlockingIOError()]
                self.assertEqual(buttons(pad, left_held=True)["cancel"], cancelled)

    def test_retained_pad_is_never_reopened_during_handoff(self):
        keys = SimpleNamespace(EV_KEY=1, BTN_NORTH=2, ABS_X=3, ABS_Y=4,
                               ABS_RX=5, ABS_RY=6, ABS_HAT0X=7, ABS_HAT0Y=8)
        pad = Mock()
        pad.active_keys.return_value = []
        pad.capabilities.return_value = {1: [2]}
        pad.absinfo.return_value = SimpleNamespace(value=128, min=0, max=255)
        with patch.dict("sys.modules", evdev=SimpleNamespace(ecodes=keys)), \
                patch.object(ob_demo, "find_dualsense", return_value=pad) as probe, \
                contextlib.ExitStack() as stack:
            retained = ob_demo.rotation_controller(stack)
            ob_demo.controller_ready(retained)
            probe.assert_called_once()
            pad.close.assert_not_called()
            pad.active_keys.return_value = [2]
            with self.assertRaises(RuntimeError):
                ob_demo.controller_ready(retained)
        pad.close.assert_called_once()

    @staticmethod
    def stop_snapshot(us, op=0, flags=36, **overrides):
        fields = dict(motor_en="0", boot_id="15", op_state=str(op), op_reason="4",
                      drive_link_us=us, drive1_state_age_us=0, drive2_state_age_us=0, drive3_state_age_us=0)
        fields.update(overrides)
        return dict(central=dict(fresh=True, central_time_us=us, op_state=op, boot_id=15),
                    drive=dict(fresh=True, central_time_us=us), wheels=[dict(unit_state=flags)]*3,
                    diagnostics=dict(fresh=True, age_ms=2, status=[dict(name="Central", values=fields)]))

    def test_fault_off_is_a_failure_even_with_lingering_c620_replies(self):
        for flags in (36, 60):
            monitor = Mock()
            monitor.store.snapshot.side_effect = [self.stop_snapshot(t, 5, flags) for t in (1000, 161000)]
            with self.assertRaisesRegex(RuntimeError, "故障停止・動力OFF確認済み（理由コード 4）"):
                stop_and_verify(Mock(boot=15, rotation_status=None), Mock(), monitor, io.StringIO())

    def test_unconfirmed_stop_requires_power_isolation(self):
        for flags, overrides in [(61, {}), (36, dict(drive_link_us=1000)), (60, dict(motor_en="1")),
                                 (36, dict(drive2_state_age_us=30000)), (36, dict(boot_id="14")),
                                 (36, dict(op_state="0"))]:
            monitor = Mock()
            monitor.store.snapshot.side_effect = [
                self.stop_snapshot(1000), self.stop_snapshot(161000, 5, flags, **overrides)]
            with patch("tools.rotation_trial.time.monotonic", side_effect=[0, 0, 1, 4]), \
                    self.assertRaisesRegex(RuntimeError, "現地で動力を遮断"):
                stop_and_verify(Mock(boot=15), Mock(), monitor, io.StringIO())

    def test_normal_stop_waits_for_motor_replies_to_end(self):
        monitor = Mock()
        monitor.store.snapshot.side_effect = [self.stop_snapshot(1000), self.stop_snapshot(161000, flags=60),
                                              self.stop_snapshot(250000)]
        stop_and_verify(Mock(boot=15, rotation_status=None), Mock(), monitor, io.StringIO())
        self.assertEqual(monitor.store.snapshot.call_count, 3)

    def test_stop_needs_new_off_interval_after_stale_snapshot(self):
        bridge, executor = Mock(boot=15), Mock()
        store = Mock()
        snap = self.stop_snapshot
        missing = snap(0)
        missing["central"] = {"fresh": False}
        store.snapshot.side_effect = [missing, snap(10000000), snap(10149999), snap(10160000)]
        bridge.rotation_status = None
        stop_and_verify(bridge, executor, SimpleNamespace(store=store), io.StringIO())
        self.assertEqual(store.snapshot.call_count, 4)
        bridge.send_mode.assert_called_once_with(link.STOP)
        self.assertFalse(bridge.ob_ready)

    def armed(self, kind=link.LIFTED):
        operator = Operator(kind)
        self.assertEqual(operator.step(WAIT), ((link.CONNECTED | link.NEUTRAL, 0), None))
        self.assertEqual(operator.step(WAIT, options=True)[1], link.ARM)
        self.assertIsNone(operator.step(PREPARE, options=True)[1])
        self.assertIsNone(operator.step(PREPARE)[1])
        return operator

    def test_neutral_then_deadman_then_left(self):
        operator = self.armed(link.GROUND)
        self.assertEqual(operator.step(READY)[1], link.RUN_TELEOP)
        self.assertEqual(operator.step(READY, r1=True), ((35, 0), None))
        for phase in (READY, ALIGN, SPIN):
            self.assertEqual(operator.step(phase, r1=True, left=True), ((3, .25), None))
        self.assertEqual(operator.step(BRAKE), (None, None))

    def test_held_start_and_second_press_rejected(self):
        with self.assertRaises(RuntimeError):
            Operator(link.MOTOR_CHECK).step(WAIT, options=True)
        with self.assertRaises(RuntimeError):
            self.armed().step(READY, options=True)

    def test_direction_without_neutral_hold_rejected(self):
        operator = self.armed()
        operator.step(READY)
        with self.assertRaises(RuntimeError):
            operator.step(READY, r1=True, left=True)

    def test_zero_stage_never_runs(self):
        operator = self.armed(link.MOTOR_CHECK)
        self.assertIsNone(operator.step(READY)[1])
        with self.assertRaises(RuntimeError):
            operator.step(READY, r1=True)

    def test_release_and_extra_controls_abort(self):
        for event in ({}, dict(r1=True), dict(cancel=True), dict(left=True), dict(options=True)):
            operator = self.armed()
            operator.step(READY)
            operator.step(READY, r1=True)
            operator.step(ALIGN, r1=True, left=True)
            with self.subTest(event=event), self.assertRaises(RuntimeError):
                operator.step(SPIN, **event)

    def test_cli_rejects_unapproved_or_ambiguous_stages(self):
        for args in (["turn-ground"], ["turn-lift"], ["turn-power"],
                     ["manual", "--candidate-r11"], ["turn-power", "--rotation-authorized", "--candidate-r11"],
                     ["turn-power", "--rotation-authorized", "--verify-turn-handoff"],
                     ["manual", "--rotation-authorized"],
                     ["turn-ground", "--rotation-authorized"],
                     ["turn-ground", "--rotation-authorized", "--wheel-signs=+xx"],
                     ["turn-power", "--rotation-authorized", "--wheel-signs=+++"]):
            with self.subTest(args=args), patch.object(ob_demo, "operate") as operate, \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                try:
                    ob_demo.main(args)
                finally:
                    operate.assert_not_called()

    def test_candidate_cannot_switch_the_operating_pair(self):
        ledger = json.loads((images.RELEASES / "CURRENT.json").read_text())["roles"]
        current = tuple(ledger[k]["release_id"] for k in ("central", "drive", "odometry"))
        self.assertEqual(tuple(images.read_image(k).tag for k in current),
                         (0x33bb37fb, 0xce277259, 0x2106c41a))
        for mode in ("manual", "check"):
            self.assertEqual(ob_demo.firmware_set(mode, False), current)
        candidate = ob_demo.CENTRAL_R11, ob_demo.DRIVE_R2, ob_demo.ODOM_100HZ_R3
        self.assertEqual(ob_demo.firmware_set("check", True), candidate)
        for mode in ob_demo.PROFILES:
            self.assertEqual(ob_demo.firmware_set(mode, False), current)
            with self.assertRaises(ValueError):
                ob_demo.firmware_set(mode, True)
            with patch.object(ob_demo, "DEPLOYED", (images.CENTRAL_R7, images.DRIVE, images.ODOM)), self.assertRaises(RuntimeError):
                ob_demo.firmware_set(mode, False)

    def test_bad_or_missing_bus_diagnostics_stop(self):
        fields = dict(drops=0, degraded_flags=0, peer_mask=15, bus_off=0,
                      peer_age_ms=5, raw_age_ms=5, raw_finite=1,
                      drive_link_age_ms=5, can3_rx_loss_events=0, drive1_mismatch=0,
                      drive2_mismatch=0, drive3_mismatch=0,
                      can1_rx_loss_events=0, odom_tx_drops=0, quality=13, sync_us=80, sync_count=5,
                      sync_age_ms=500, odom_link_age_ms=50, min_us=9200, max_us=10500,
                      drive1_boot=2, drive2_boot=3, drive3_boot=4, odom_boot=5)
        fields.update(odom_link_us=200000, drive_link_us=100000)
        snap = dict(central=dict(fresh=True, boot_id=1), drive=dict(fresh=True), odom=dict(fresh=True),
                    diagnostics=dict(fresh=True, age_ms=9, status=[dict(name="Central", values=fields)]),
                    wheels=[dict(fault_code=0, unit_state=36, steer_rad=.1, wheel_rad_s=0)]*3)
        def read():
            inspection = Inspection()
            baseline = dict(fields, odom_link_us=0, drive_link_us=0,
                            odom_tx_drops=0, can1_rx_loss_events=0, can3_rx_loss_events=0)
            inspection.observe(snap["central"], baseline, 0)
            return readings(snap, inspection)
        self.assertEqual(read()[1], (2, 3, 4, 5))
        for key, value in (("can1_rx_loss_events", 1), ("can3_rx_loss_events", 1), ("drive2_mismatch", 2),
                           ("odom_tx_drops", 1), ("degraded_flags", 32768),
                           ("max_us", 20001), ("sync_us", 1001), ("peer_mask", 7),
                           ("drive_link_age_ms", -1), ("drive_link_age_ms", 241),
                           ("peer_age_ms", 241), ("sync_age_ms", 1991), ("odom_link_age_ms", 991),
                           ("raw_age_ms", 241), ("raw_finite", 0), ("odom_boot", 0)):
            old, fields[key] = fields[key], value
            if key in ("can1_rx_loss_events", "can3_rx_loss_events", "odom_tx_drops", "max_us"):
                self.assertEqual(read()[1], (2, 3, 4, 5))
            else:
                with self.subTest(key=key), self.assertRaises(RuntimeError):
                    read()
            fields[key] = old
        fields.update(odom_tx_fault_reason=1)
        self.assertEqual(read()[1], (2, 3, 4, 5))
        fields.update(odom_fault_cause=1, odom_fault_at_us=10)
        with self.assertRaises(RuntimeError):
            read()
        fields.update(odom_recovery_us=1000010)
        self.assertEqual(read()[1], (2, 3, 4, 5))
        fields.pop("can1_rx_loss_events")
        with self.assertRaises(RuntimeError):
            read()

    def test_layouts(self):
        for op, size, vals in (
            (link.ROTATION_SETUP, 54, (12, 1, 10, 11, 12, 13, 29, 3, 5)),
            (link.ROTATION_STATUS, 32, (100000, 29, 3, 4, 5, 0, -90., -90., 90., .25))
        ):
            raw = link.LAYOUT[op].pack(*vals)
            self.assertEqual(len(raw), size)
            self.assertEqual(link.LAYOUT[op].unpack(link.decode(link.encode(op, 73, raw)).payload), vals)


EXE = Path(__file__).resolve().parents[1] / "central_firmware/build/host/rotation_trial_test"


@unittest.skipUnless(EXE.exists(), "build the host rotation_trial_test first")
class WireTest(unittest.TestCase):
    """Connect the operator loop to the real central and drive application tests."""

    def setUp(self):
        self.proc = subprocess.Popen([str(EXE), "--pipe"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(self.shutdown)
        self.pending = bytearray()
        self.decoder = link.Decoder()
        self.seq = self.sample = self.req = 0
        self.us = 100000
        self.boot = self.epoch = 0
        self.valid = self.ob_ready = False
        self.ob_mode = "rotation"
        self.rotation_status = None
        self.store = self
        self.sync = SimpleNamespace(central_us=lambda ns: ns//1000)
        self.clock = SimpleNamespace(monotonic=lambda: self.us*1e-6, monotonic_ns=lambda: self.us*1000)
        self.telemetry = Telemetry("serial")
        self.fields = dict(sync_us=20, sync_count=5, sync_age_ms=1)

    def shutdown(self):
        self.proc.stdin.close()
        self.proc.stdout.close()
        self.assertEqual(self.proc.wait(timeout=3), 0)

    def send(self, kind, data):
        self.assertTrue(self.ob_ready or kind == link.HELLO)
        self.seq += 1
        self.pending += link.encode(kind, self.seq, data)

    def send_mode(self, action):
        self.req += 1
        self.send(link.MODE_REQ, link.LAYOUT[link.MODE_REQ].pack(action, self.req))

    def spin_once(self, timeout_sec=0):
        self.proc.stdin.write(struct.pack("<H", len(self.pending)) + self.pending)
        self.proc.stdin.flush()
        self.pending.clear()
        while True:
            data = self.proc.stdout.read(1)
            self.assertTrue(data)
            if data == b"\0" and not self.decoder.buf:
                break
            for p in self.decoder.feed(data):
                v = link.LAYOUT[p.type].unpack(p.payload)
                if p.type == link.HELLO:
                    self.boot, self.epoch = v[3:]
                    self.valid = v[0] == 1
                else:
                    self.telemetry.observe(p.type, *v)
                if p.type == link.STATE_FAST:
                    self.state = v[7]
                    self.fields.update(motor_en=str(v[9]), degraded_flags=v[10], boot_id=str(self.boot),
                                       op_state=str(v[7]), op_reason=str(v[8]))
                if p.type == link.DRIVE_STATE:
                    self.wheels = [dict(unit_state=v[13+i], fault_code=v[16+i],
                                        steer_rad=math.radians(v[1+i]), wheel_rad_s=v[4+i]*math.pi/30)
                                   for i in range(3)]
                if p.type == link.ROTATION_STATUS:
                    self.rotation_status = v
        self.us += 5000

    def snapshot(self):
        diag = dict(self.fields, drops=self.decoder.drops, **self.telemetry.fields(self.us, None))
        return dict(central=dict(fresh=True, central_time_us=self.us, boot_id=self.boot,
                                 control_epoch=self.epoch, op_state=self.state),
                    drive=dict(fresh=True, central_time_us=self.us), odom=dict(fresh=True),
                    diagnostics=dict(fresh=True, age_ms=10, status=[dict(name="Central", values=diag)]),
                    wheels=self.wheels)

    def test_operator_to_drives_and_back(self):
        for mode in ("turn-power", "turn-lift", "turn-ground"):
            self.rotation_status = None
            self.send(link.HELLO, link.LAYOUT[link.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0))
            for _ in range(30):
                self.spin_once()
            inspection = Inspection()
            inspection.sample(self.snapshot())
            for _ in range(30):
                self.spin_once()
            stage_ticks = {}

            def buttons(_, **_kwargs):
                phase = self.rotation_status[3]
                count = stage_ticks.get(phase, 0)
                stage_ticks[phase] = count + 1
                if phase == WAIT:
                    return dict(options=count == 5)
                if mode != "turn-power" and phase in (READY, ALIGN, SPIN):
                    return dict(r1=phase != READY or count > 2, left=phase != READY or count > 5)
                return {}

            args = SimpleNamespace(mode=mode, rotation_authorized=True,
                                   wheel_signs="-+-" if mode == "turn-ground" else None)
            with patch("tools.rotation_trial.time", self.clock), patch("tools.rotation_trial.buttons", buttons), \
                    tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(run_trial(args, self, self, self, io.StringIO(), Path(folder), Mock(), inspection), 0)
                self.assertTrue((Path(folder)/"result.json").exists())
                self.assertEqual(self.state, 0)
                self.assertEqual(self.fields["motor_en"], "0")
                self.assertEqual(SPIN in stage_ticks, mode != "turn-power")
