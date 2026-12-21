"""No devices. Exercise the local operator and the exact host-bin/3 wire shapes."""

import contextlib
import copy
import io
import json
import math
import struct
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tools import ob_demo
from tools.constants.robot_constants import CONSTANTS_HASH
from tools.dsd.telemetry import Telemetry
from tools.link import dsd_link as link
from tools.rotation_trial import (
    TrialLog, Operator, WAIT, PREPARE, READY, ALIGN, SPIN, BRAKE,
    counter_baseline, readings, run_trial, stop_and_verify,
)


class RotationTest(unittest.TestCase):
    def test_stalled_disk_does_not_block_input_and_preserves_order(self):
        entered, release = threading.Event(), threading.Event()
        lines = []

        def write(text):
            entered.set()
            if not release.wait(2):
                raise TimeoutError("producer blocked on storage")
            lines.append(text)

        with TrialLog(SimpleNamespace(write=write)) as log:
            log.write("start")
            self.assertTrue(entered.wait(1))
            try:
                for i in range(128):
                    log.write(str(i))
                with self.assertRaisesRegex(RuntimeError, "滞留"):
                    log.write("overflow")
            finally:
                release.set()
        self.assertEqual(lines, ["start"] + list(map(str, range(128))))

    def test_storage_error_prevents_success(self):
        with self.assertRaisesRegex(RuntimeError, "書込み失敗"):
            with TrialLog(Mock(write=Mock(side_effect=OSError("disk full")))) as log:
                log.write("sample")

    def test_controller_scope(self):
        with patch.object(ob_demo, "controller_ready", side_effect=RuntimeError("missing pad")) as ready:
            ob_demo.check_initial_input("check")
            ready.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "missing pad"):
                ob_demo.check_initial_input("manual")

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
            # Moderate resting stick drift (~0.14) must not falsely abort a trial.
            pad.absinfo.side_effect = lambda code: SimpleNamespace(
                min=0, max=255, value=146 if code == e.ABS_X else 128)
            pad.read.side_effect = [BlockingIOError()]
            self.assertFalse(any(buttons(pad).values()))
            pad.absinfo.side_effect = None
            pad.absinfo.return_value = SimpleNamespace(min=0, max=255, value=128)
            for code, value, expected_label in ((e.BTN_TR, 0, "R1"), (13, 1, "KEY_13")):
                pad.read.side_effect = [noise, [SimpleNamespace(type=e.EV_KEY, code=code, value=value)],
                                        BlockingIOError()]
                state = buttons(pad)
                self.assertTrue(state["cancel"])
                self.assertIn(expected_label, state["cancel_reason"])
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
                state = buttons(pad, inspecting=True)
                self.assertTrue(state["cancel"])
                self.assertTrue(state["cancel_reason"])
            pad.active_keys.return_value = [e.BTN_TR]
            pad.absinfo.side_effect = lambda code: SimpleNamespace(
                min=0, max=255, value=40 if code == e.ABS_RX else 128)
            for values, cancelled in [((48, 33, 40), False), ((42, 128, 40), True)]:
                pad.read.side_effect = [[SimpleNamespace(type=e.EV_ABS, code=e.ABS_RX, value=x)
                                         for x in values], BlockingIOError()]
                self.assertEqual(buttons(pad, left_held=True)["cancel"], cancelled)

    def test_right_stick_vertical_tolerance(self):
        from tools.rotation_trial import buttons
        e = SimpleNamespace(BTN_START=5, BTN_TR=6, ABS_X=7, ABS_Y=8, ABS_RX=9,
                            ABS_RY=10, ABS_HAT0X=11, ABS_HAT0Y=12)
        pad = Mock()
        pad.read.side_effect = BlockingIOError
        with patch.dict("sys.modules", evdev=SimpleNamespace(ecodes=e)):
            for inspecting, tilt, cancel in [(False, 35, False), (False, 60, True), (True, 35, True)]:
                pad.active_keys.return_value = [] if inspecting else [e.BTN_TR]
                axes = {e.ABS_RX: 0 if inspecting else -80, e.ABS_RY: tilt}
                pad.absinfo.side_effect = lambda code: SimpleNamespace(min=-100, max=100,
                                                                      value=axes.get(code, 0))
                self.assertEqual(buttons(pad, inspecting=inspecting, left_held=not inspecting)["cancel"], cancel)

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

    def test_stop_needs_new_off_interval_after_stale_snapshot(self):
        bridge, executor = Mock(boot=15), Mock()
        store = Mock()
        def snap(us):
            return dict(central=dict(fresh=True, central_time_us=us, op_state=0, boot_id=15),
                        drive=dict(fresh=True, central_time_us=us), wheels=[dict(unit_state=36)]*3,
                        diagnostics=dict(fresh=True, age_ms=2, status=[dict(name="Central", values=dict(motor_en="0"))]))
        missing = snap(0)
        missing["central"] = {"fresh": False}
        store.snapshot.side_effect = [missing, snap(10000000), snap(10149999), snap(10160000)]
        bridge.rotation_status = None
        stop_and_verify(bridge, executor, SimpleNamespace(store=store), io.StringIO())
        self.assertEqual(store.snapshot.call_count, 4)
        bridge.send_mode.assert_called_once_with(link.STOP)
        self.assertFalse(bridge.ob_ready)

    def test_clear_fault_retry_and_failures(self):
        bridge, monitor = Mock(valid=True, build_id=0xe70bf3c6), Mock()
        fields = {"motor_en": "0"}
        c = dict(fresh=True, op_state=5)
        monitor.store.snapshot.return_value = dict(central=c, diagnostics=dict(
            fresh=True, status=[dict(name="Central", values=fields)]))

        def run():
            with patch.object(ob_demo, "drain_executor"), contextlib.redirect_stdout(io.StringIO()), \
                    patch.object(ob_demo.time, "monotonic", side_effect=(i / 20 for i in range(200))):
                return ob_demo.clear_fault(bridge, monitor, None, lambda: True, bridge.build_id,
                                           ob_demo.CENTRAL_20261221_R11)

        bridge.valid = False
        with self.assertRaisesRegex(RuntimeError, "中央と通信できません"):
            run()
        bridge.send_mode.assert_not_called()
        bridge.valid = True
        fields["motor_en"] = "1"
        with self.assertRaisesRegex(RuntimeError, "動力OFFではありません"):
            run()
        bridge.send_mode.assert_not_called()
        fields["motor_en"] = "0"
        with self.assertRaisesRegex(RuntimeError, "CLEAR_FAULT後も"):
            run()
        self.assertGreater(bridge.send_mode.call_count, 1)
        self.assertTrue(all(call.args == (link.CLEAR_FAULT,) for call in bridge.send_mode.call_args_list))
        bridge.send_mode.side_effect = lambda _: c.update(op_state=0)
        self.assertEqual(run(), 0)

    def test_fault_off(self):
        bridge = Mock(boot=15, epoch=2, ob_mode="rotation", valid=True, rotation_status=None)
        bridge.decoder.drops = 0
        monitor, log, output = Mock(), io.StringIO(), io.StringIO()

        def snap(us, motor="0", unit=36):
            return dict(central=dict(fresh=True, central_time_us=us, op_state=5, boot_id=15),
                        drive=dict(fresh=True, central_time_us=us),
                        wheels=[dict(unit_state=unit, fault_code=i) for i in (1024, 0, 1024)],
                        diagnostics=dict(fresh=True, age_ms=2, status=[
                            dict(name="Central", values=dict(motor_en=motor, op_reason="7"))]))

        monitor.store.snapshot.side_effect = [snap(1), snap(150002)]
        with contextlib.redirect_stdout(output), self.assertRaisesRegex(RuntimeError, "動力OFF確認済み"):
            stop_and_verify(bridge, Mock(), monitor, log)
        self.assertIn("op_reason=7, drive_faults=[1024, 0, 1024]", output.getvalue())
        self.assertEqual(json.loads(log.getvalue())["central"], snap(150002)["central"])

        initial = dict(central=dict(boot_id=15, control_epoch=2))
        monitor.store.snapshot.side_effect = [initial, snap(1), snap(150002)]
        bridge.send.side_effect = ValueError("original trial error")
        args = SimpleNamespace(mode="turn-power", rotation_authorized=True, wheel_signs=None)
        with patch("tools.rotation_trial.trial_baseline", return_value=(1, 2, 3, 4)), \
                contextlib.redirect_stdout(output), self.assertRaisesRegex(ValueError, "original trial error"):
            run_trial(args, bridge, monitor, Mock(), log, None, Mock())
        self.assertEqual(len(log.getvalue().splitlines()), 2)

        for unsafe in (snap(150002, motor="1"), snap(150002, unit=60)):
            monitor.store.snapshot.side_effect = [snap(1), unsafe]
            with patch("tools.rotation_trial.time.monotonic", side_effect=[0, 0, 1, 4]), \
                    self.assertRaisesRegex(RuntimeError, "未確認"):
                stop_and_verify(bridge, Mock(), monitor, log, unwinding=True)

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
                     ["manual", "--candidate-r8"], ["turn-power", "--rotation-authorized", "--candidate-r8"],
                     ["turn-power", "--rotation-authorized", "--verify-turn-handoff"],
                     ["manual", "--rotation-authorized"],
                     ["check", "--v3-20261221", "--candidate-r8"], ["manual", "--no-upper"],
                     ["turn-ground", "--rotation-authorized"],
                     ["turn-ground", "--rotation-authorized", "--wheel-signs=+xx"],
                     ["turn-power", "--rotation-authorized", "--wheel-signs=+++"]):
            with self.subTest(args=args), patch.object(ob_demo, "operate") as operate, \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                try:
                    ob_demo.main(args)
                finally:
                    operate.assert_not_called()

    def test_firmware_set(self):
        with patch.object(ob_demo, "firmware_pair", return_value=("central", "odom")) as pair:
            self.assertEqual(ob_demo.firmware_set("check"), ("central", ob_demo.DRIVE, "odom"))
            pair.assert_called_once_with("check", False)
        for mode in ("check", "manual", *ob_demo.PROFILES):
            self.assertEqual(ob_demo.firmware_set(mode, v3_20261221_r9=True),
                             (ob_demo.CENTRAL_20261221_R9, ob_demo.DRIVE_20261221_R3, ob_demo.ODOM_20261221))
            self.assertEqual(ob_demo.firmware_set(mode, v3_20261221_r8=True),
                             (ob_demo.CENTRAL_20261221_R8, ob_demo.DRIVE_20261221_R3, ob_demo.ODOM_20261221))
            self.assertEqual(ob_demo.firmware_set(mode, v3_20261221_r7=True),
                             (ob_demo.CENTRAL_20261221_R7, ob_demo.DRIVE_20261221_R2, ob_demo.ODOM_20261221))
            self.assertEqual(ob_demo.firmware_set(mode, v3_20261221_r6=True),
                             (ob_demo.CENTRAL_20261221_R6, ob_demo.DRIVE_20261221_R2, ob_demo.ODOM_20261221))
            self.assertEqual(ob_demo.firmware_set(mode, v3_20261221_r3=True),
                             (ob_demo.CENTRAL_20261221_R3, ob_demo.DRIVE_20261221_R2, ob_demo.ODOM_20261221))
            self.assertEqual(ob_demo.firmware_set(mode, v3_20261221=True),
                             (ob_demo.CENTRAL_20261221_R2, ob_demo.DRIVE_20261221, ob_demo.ODOM_20261221))
        with self.assertRaises(ValueError):
            ob_demo.firmware_set("check", candidate_r8=True, v3_20261221=True)
        # --current dynamically tracks firmware/releases/CURRENT.json
        cur = ob_demo.firmware_set("check", current=True)
        self.assertEqual(len(cur), 3)
        self.assertEqual(cur, ob_demo.read_current_release_ids())
        with patch.object(ob_demo, "operate", return_value=0) as operate:
            self.assertEqual(ob_demo.main(["clear-fault", "--current", "--no-upper"]), 0)
            self.assertEqual(operate.call_args.args[0].mode, "clear-fault")
            self.assertTrue(operate.call_args.args[0].current)

    def test_cli_r3(self):
        with patch.object(ob_demo, "operate", return_value=0) as operate, contextlib.redirect_stderr(io.StringIO()):
            for flag in ("--candidate-r8", "--v3-20261221"):
                self.assertRaises(SystemExit, ob_demo.main, ["check", flag, "--v3-20261221-r3"])
            operate.assert_not_called()
            self.assertEqual(ob_demo.main(["turn-power", "--rotation-authorized", "--v3-20261221-r3"]), 0)
            self.assertTrue(operate.call_args.args[0].v3_20261221_r3)

    def test_cli_isolated_v3(self):
        for args in (["check"], ["turn-power", "--rotation-authorized"]):
            with self.subTest(args=args), patch.object(ob_demo, "operate", return_value=0) as operate:
                self.assertEqual(ob_demo.main([*args, "--v3-20261221", "--no-upper"]), 0)
                options = operate.call_args.args[0]
                self.assertTrue(options.v3_20261221)
                self.assertTrue(options.no_upper)
                self.assertEqual(options.mode, args[0])

    @patch("tools.dsd.report.tty_path", lambda path: path == "/dev/dsd-central")
    def test_isolated_inspection_window(self):
        expected = ["3742ebea"] * 3 + ["2106c41a"]
        fields = dict(motor_en="0", constants_hash=hex(CONSTANTS_HASH), build_id="23",
                      drops="0", degraded_flags="0", sync_us="1000", sync_age_ms="100",
                      raw_age_ms="10", min_us="10000", max_us="20000", quality="5",
                      raw_finite="1", transport="serial")
        for name, tag in zip(("drive1", "drive2", "drive3", "odom"), expected):
            fields[name + "_tag"] = tag
        fresh = dict(fresh=True, age_ms=8)
        snap = dict(central=dict(fresh, boot_id=3, control_epoch=9, op_state=0),
                    diagnostics=dict(fresh, status=[dict(name="Central", values=fields)]),
                    wheels=[dict(fresh, unit_state=36, fault_code=0, steer_rad=0.) for _ in range(3)],
                    power=dict(fresh, can_drops=0, usb_drops=15))
        window = dict(no_upper=True, baseline=copy.deepcopy(snap), window_ms=3000)
        self.assertIn("隔離(--no-upper)", ob_demo.summary(snap, no_upper=True))
        report = ob_demo.inspect(snap, 23, expected, **window)
        checks = {c["check"]: c for c in report["checks"]}
        self.assertNotIn("J301", checks)
        self.assertNotIn("FAIL", [c["result"] for c in checks.values()])
        self.assertEqual(checks["CAN drops"]["result"], "WARN")
        self.assertEqual(checks["CAN drops"]["window_delta"]["usb_drops"], 0)
        for source, key, value, reason in (
            (snap["power"], "usb_drops", 16, "CAN drops"),
            (fields, "drive2_tag", "deadbeef", "OB peers"),
            (fields, "quality", "7", "ODOM valid"),
        ):
            with self.subTest(reason=reason), patch.dict(source, {key: value}):
                report, failed = ob_demo.inspection_result(snap, 23, expected, 5.5, 8, **window)
                self.assertTrue(failed)
                self.assertEqual([c["check"] for c in report["checks"] if c["result"] == "FAIL"], [reason])

    def test_candidate_cannot_switch_the_operating_pair(self):
        current = ob_demo.CENTRAL_R7, ob_demo.ODOM_100HZ_R3
        candidate = ob_demo.CENTRAL_R8, ob_demo.ODOM_100HZ_R4
        self.assertEqual(ob_demo.firmware_pair("check", True), candidate)
        for mode in ob_demo.PROFILES:
            self.assertEqual(ob_demo.firmware_pair(mode, False), current)
            with self.assertRaises(ValueError):
                ob_demo.firmware_pair(mode, True)
            with patch.object(ob_demo, "CENTRAL", candidate[0]), self.assertRaises(RuntimeError):
                ob_demo.firmware_pair(mode, False)

    def test_bad_or_missing_bus_diagnostics_stop(self):
        fields = dict(drops=0, degraded_flags=0, peer_mask=15, bus_off=0,
                      peer_age_ms=5, raw_age_ms=5, raw_finite=1,
                      drive_link_age_ms=5, can3_rx_loss_events=0, drive1_mismatch=0,
                      drive2_mismatch=0, drive3_mismatch=0,
                      can1_rx_loss_events=0, odom_tx_drops=0, quality=13, sync_us=80,
                      sync_age_ms=500, odom_link_age_ms=50, min_us=9200, max_us=10500,
                      drive1_boot=2, drive2_boot=3, drive3_boot=4, odom_boot=5)
        snap = dict(central=dict(fresh=True), drive=dict(fresh=True), odom=dict(fresh=True),
                    diagnostics=dict(fresh=True, age_ms=9, status=[dict(name="Central", values=fields)]),
                    wheels=[dict(fault_code=0, unit_state=36, steer_rad=.1, wheel_rad_s=0)]*3)
        self.assertEqual(readings(snap)[1], (2, 3, 4, 5))
        for key, value in (("can1_rx_loss_events", 1), ("can3_rx_loss_events", 1), ("drive2_mismatch", 2),
                           ("odom_tx_drops", 1), ("degraded_flags", 32768),
                           ("quality", 0), ("max_us", 20001), ("sync_us", 1001), ("peer_mask", 7),
                           ("drive_link_age_ms", -1), ("drive_link_age_ms", 241),
                           ("peer_age_ms", 241), ("sync_age_ms", 1991), ("odom_link_age_ms", 991),
                           ("raw_age_ms", 241), ("raw_finite", 0), ("odom_boot", 0)):
            old, fields[key] = fields[key], value
            with self.subTest(key=key), self.assertRaisesRegex(RuntimeError, key if key != "odom_boot" else "起動番号"):
                readings(snap)
            fields[key] = old
        for key in ("odom_tx_fault_reason", "odom_fault_cause"):
            fields[key] = 1
            with self.assertRaises(RuntimeError):
                readings(snap)
            del fields[key]
        # With an explicit trial baseline, historical cumulative counters and
        # prior fault reasons are admissible; any new increment stops immediately.
        fields["odom_tx_drops"] = 106
        fields["can1_rx_loss_events"] = 3
        fields["can3_rx_loss_events"] = 2
        fields["odom_tx_fault_reason"] = 6
        base = counter_baseline(snap)
        self.assertEqual(readings(snap, baseline=base)[1], (2, 3, 4, 5))
        for key in ("odom_tx_drops", "can1_rx_loss_events", "can3_rx_loss_events"):
            fields[key] += 1
            with self.subTest(delta_key=key), self.assertRaises(RuntimeError):
                readings(snap, baseline=base)
            fields[key] -= 1
        fields["odom_tx_drops"] = fields["can1_rx_loss_events"] = fields["can3_rx_loss_events"] = 0
        del fields["odom_tx_fault_reason"]
        fields.pop("can1_rx_loss_events")
        with self.assertRaises(RuntimeError):
            readings(snap)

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
        self.fields = dict(sync_us=20, sync_age_ms=1)

    def shutdown(self):
        self.proc.stdin.close()
        self.proc.stdout.close()
        self.assertEqual(self.proc.wait(timeout=3), 0)

    def send(self, kind, data):
        self.assertTrue(self.ob_ready or kind == link.HELLO)
        self.seq += 1
        self.pending += link.encode(kind, self.seq, data)

    def send_rotation_arm(self, data):
        self.send(link.TELEOP_INPUT, data)
        self.send_mode(link.ARM)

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
                    self.fields.update(motor_en=str(v[9]), degraded_flags=v[10])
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
                self.assertEqual(run_trial(args, self, self, self, io.StringIO(), Path(folder), Mock()), 0)
                self.assertTrue((Path(folder)/"result.json").exists())
                self.assertEqual(self.state, 0)
                self.assertEqual(self.fields["motor_en"], "0")
                self.assertEqual(SPIN in stage_ticks, mode != "turn-power")
