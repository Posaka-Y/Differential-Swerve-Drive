"""Offline integration with the C probe state machine and a synthetic clock."""
from contextlib import contextmanager
import ctypes as ct
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

import upper_z_probe as z


class ProbeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[2] / "firmware"
        directory = tempfile.TemporaryDirectory(dir=root/"build")
        cls.addClassCleanup(directory.cleanup)
        cls.so = str(Path(directory.name)/"probe.so")
        subprocess.run(["cc", "-shared", "-fPIC", "-std=c11", "-DUPPER_CAN_MAINTENANCE",
                        "-DZ_HOST_BRIDGE", "-Iinclude", "-Iupper_body",
                        "tests/upper_z_probe_test.c", "upper_body/arm_homing.c", "-lm",
                        "-o", cls.so], cwd=root, check=True)

    def setUp(self):
        self.c = ct.CDLL(self.so)
        self.c.test_reset()
        self.tool = Mock(uid=bytes([1])+bytes(11))
        self.pad = Mock()
        self.pad.sample.side_effect = [(True, True), (True, False), (True, True)] + [(True, False)]*1500
        self.ops = []
        self.tool.bus.send.side_effect = self.send
        self.tool.receive.side_effect = self.receive
        self.t = 0
        clock = patch.object(z, "time").start()
        self.addCleanup(patch.stopall)
        clock.monotonic.side_effect = lambda: self.t
        clock.sleep.side_effect = self.advance
        patch("upper_servo.time", clock).start()

    def advance(self, duration):
        self.t += duration
        self.c.test_advance(round(duration*1e6))

    def send(self, packet):
        self.ops.append(packet[:4])
        self.c.test_send(packet)

    def receive(self):
        self.advance(.001)
        data = ct.create_string_buffer(32)
        if self.c.test_read(data):
            return data.raw

    def test_breakaway_disables_before_next_step(self):
        result = z.run_once(self.tool, self.pad, torque_steps=True)
        self.assertEqual(result[:3], (z.DONE, 0, 443))
        self.assertEqual(result[4], 257)
        self.assertEqual(self.ops.count(b"ZGO!"), 1)

    def test_mapping_consumes_boot_without_enabling(self):
        self.assertAlmostEqual(z.read_mapping(self.tool)["kt"], .38)
        with self.assertRaises(RuntimeError):
            z.run_once(self.tool, self.pad)
        self.assertEqual(self.ops, [b"ZOBS", b"ZKTR", b"ZOBS"])

    def test_lift(self):
        with self.assertRaises(ValueError):
            z.run_once(self.tool, self.pad, lift_10mm=True)
        self.assertFalse(self.ops)
        result = z.run_once(self.tool, self.pad, shared_power=MagicMock(),
                            trial_timeout=True, lift_10mm=True)
        self.assertEqual(result[:2], (z.DONE, 0))
        self.assertGreater(result[2], 640)
        self.assertEqual(self.ops.count(b"ZGO!"), 1)

    def test_three_speed_segments_one_enable(self):
        result = z.run_once(self.tool, self.pad, shared_power=MagicMock(),
                            trial_timeout=True, speed_sweep=True)
        stages = z.sweep_results(self.tool)
        self.assertEqual(sum(row["samples"] for row in stages), result[2])
        self.assertTrue(all(row["samples"] for row in stages))
        self.assertEqual(self.ops.count(b"ZARM"), 1)
        self.assertEqual(self.ops.count(b"ZGO!"), 1)

    def test_complete(self):
        self.assertEqual(z.run_once(self.tool, self.pad)[:3], (z.DONE, 0, 120))
        self.assertEqual(self.ops.count(b"ZGO!"), 1)
        self.assertEqual(self.ops[-2:], [b"ZOFF", b"ZOBS"])
        with self.assertRaises(RuntimeError):
            z.run_once(self.tool, self.pad)
        self.assertEqual(self.ops.count(b"ZGO!"), 1)

    def test_shared_power_enters_after_options_and_exits_after_disable(self):
        @contextmanager
        def power():
            self.assertEqual(self.ops, [b"ZOBS"])
            self.ops.append(b"POWER_ON")
            try:
                yield
            finally:
                self.ops.append(b"POWER_OFF")

        self.assertEqual(z.run_once(self.tool, self.pad, shared_power=power())[:3],
                         (z.DONE, 0, 120))
        self.assertEqual(self.ops[:4], [b"ZOBS", b"POWER_ON", b"ZPRE", b"ZARM"])
        self.assertEqual(self.ops[-3:], [b"ZOFF", b"ZOBS", b"POWER_OFF"])

    def test_shared_power_aborts_when_pad_is_lost(self):
        self.pad.sample.side_effect = [(True, False), (True, True), (True, False), OSError()]

        @contextmanager
        def power():
            try:
                yield
            finally:
                self.ops.append(b"POWER_OFF")

        with self.assertRaises(OSError):
            z.run_once(self.tool, self.pad, shared_power=power())
        self.assertEqual(self.ops[-3:], [b"ZGO!", b"ZOFF", b"POWER_OFF"])
        self.assertEqual(self.c.test_state(), z.ABORTED)

    def test_shared_power_stays_off_with_no_new_options(self):
        self.pad.sample.side_effect = [(True, True), OSError()]
        power = MagicMock()
        with self.assertRaises(OSError):
            z.run_once(self.tool, self.pad, shared_power=power)
        power.__enter__.assert_not_called()
        self.assertEqual(self.ops, [b"ZOBS"])

    def test_shared_relay_still_opens_if_z_stop_transport_fails(self):
        self.pad.sample.side_effect = [(True, False), (True, True), (True, False), OSError()]

        def fail_stop(packet):
            if packet[:4] == b"ZOFF":
                raise TimeoutError("J301 lost")
            self.send(packet)

        @contextmanager
        def power():
            try:
                yield
            finally:
                self.ops.append(b"POWER_OFF")

        self.tool.bus.send.side_effect = fail_stop
        with self.assertRaisesRegex(TimeoutError, "J301 lost"):
            z.run_once(self.tool, self.pad, shared_power=power())
        self.assertEqual(self.ops[-2:], [b"ZGO!", b"POWER_OFF"])

    def test_trial_timeout_is_only_requested_in_preparation(self):
        z.run_once(self.tool, self.pad, trial_timeout=True)
        commands = [call.args[0] for call in self.tool.bus.send.call_args_list]
        self.assertEqual([struct.unpack_from("<I", p, 8)[0] for p in commands
                          if p[:4] == b"ZPRE"], [1])

    def test_held_only(self):
        self.pad.sample.side_effect = [(True, True)]*4+[OSError()]
        with self.assertRaises(OSError):
            z.run_once(self.tool, self.pad)
        self.assertNotIn(b"ZARM", self.ops)
        self.assertEqual(self.ops[-1], b"ZOFF")

    def test_lost_pad(self):
        self.pad.sample.side_effect = [(True,False), (True,True), (True,False), OSError()]
        with self.assertRaises(OSError):
            z.run_once(self.tool, self.pad)
        self.assertEqual(self.ops[-2:], [b"ZGO!", b"ZOFF"])
        self.assertEqual(self.c.test_state(), z.ABORTED)

    def test_lost_arm_reply(self):
        self.tool.receive.side_effect = lambda: self.advance(.01) if self.ops[-1]==b"ZARM" else self.receive()
        with self.assertRaises(TimeoutError):
            z.run_once(self.tool, self.pad)
        self.assertNotIn(b"ZGO!", self.ops)
        self.assertEqual(self.c.test_state(), z.ABORTED)

    def test_stalled_host(self):
        def pause(packet):
            self.send(packet)
            if packet[:4]==b"ZGO!":
                self.advance(.1)
        self.tool.bus.send.side_effect = pause
        with self.assertRaises(TimeoutError):
            z.run_once(self.tool, self.pad)
        self.assertEqual(self.c.test_state(), z.ABORTED)
        self.assertNotIn(b"ZKEY", self.ops)

    def test_supply_fault_during_motion(self):
        from test_upper_z_supply import Link, battery
        from upper_z_supply import SupplyGuard, SupplyFault
        link = Link()
        guard = self.tool.guard = SupplyGuard(link, lambda: self.t)
        link.idle()
        for n in range(1,4):
            link.push(battery(n))
            guard.check(warming=True)
            self.advance(.02)

        def inject(packet):
            self.send(packet)
            if packet[:4] == b"ZKEY":
                link.push(battery(4, (25275,39)))
        self.tool.bus.send.side_effect = inject
        with self.assertRaisesRegex(SupplyFault, '25275'):
            z.run_once(self.tool,self.pad)
        self.assertEqual(self.ops[-1], b'ZOFF')
        self.assertEqual(self.c.test_state(),z.ABORTED)
        with self.assertRaisesRegex(SupplyFault, 'latched'):
            z.run_once(self.tool,self.pad)
        self.assertEqual(self.ops.count(b'ZGO!'),1)

    def test_supply_telemetry_loss(self):
        from test_upper_z_supply import Link, battery
        from upper_z_supply import SupplyGuard, SupplyFault
        link = Link()
        self.tool.guard = SupplyGuard(link, lambda: self.t)
        link.idle()
        for n in range(1,4):
            link.push(battery(n))
            self.tool.guard.check(warming=True)
            self.advance(.02)
        with self.assertRaisesRegex(SupplyFault, 'stale report'):
            z.run_once(self.tool,self.pad)
        self.assertIn(b'ZKEY', self.ops)
        self.assertEqual(self.ops[-1], b'ZOFF')
        self.assertEqual(self.c.test_state(), z.ABORTED)
