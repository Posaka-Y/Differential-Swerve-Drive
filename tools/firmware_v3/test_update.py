"""No physical port is opened. Covers the CLI gates and application identity checks."""

import io
import struct
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from tools.constants.robot_constants import CONSTANTS_HASH
from tools.link import dsd_link as wire

from . import __main__ as cli
from .client import Peer, Relay
from .images import DRIVE, ODOM, check_image, read_image


class Checks(unittest.TestCase):
    def test_default_is_offline(self):
        with patch.object(cli, "hardware") as hw, redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main([]), 0)
            self.assertEqual(cli.main(["verify"]), 0)
            hw.assert_not_called()

    def test_reject_incomplete_hardware_arguments(self):
        for args in (
            ["install"],
            ["identify", "--unit", "3"],
            ["restore", "--unit", "1", "--motor-power-off"],
            ["restore-faulted-odom", "--unit", "1"],
            ["recover-v3", "--unit", "4", "--robot-root", "."],
            ["verify", "--motor-power-off"],
        ):
            with (
                self.subTest(args=args),
                redirect_stderr(io.StringIO()),
                patch.object(cli, "hardware") as hw,
            ):
                with self.assertRaises(SystemExit):
                    cli.main(args)
                hw.assert_not_called()

    def test_image_slot_role_and_tag(self):
        for name in (DRIVE, ODOM):
            img = read_image(name)
            for offset in (0, 4, 512, 532, 536, 540, len(img.data) - 1):
                altered = bytearray(img.data)
                altered[offset] ^= 1
                with self.assertRaises(ValueError):
                    check_image(img.role, altered, img.tag)
            other = "drive" if name == ODOM else "odometry"
            with self.assertRaises(ValueError):
                check_image(other, img.data, img.tag)

    def test_drive_output_and_version(self):
        for flags in (0, 37, 44, 52, 100, 164):
            p = Peer(1)
            data = bytearray(64)
            struct.pack_into("<QI", data, 16, 9, 1)
            struct.pack_into("<HH", data, 56, flags, 1)
            with self.assertRaises(ValueError):
                p.observe(0x2B1, data)
        p = Peer(1)
        for wrong in [
            (3, CONSTANTS_HASH ^ 1, 1, 7),
            (3, CONSTANTS_HASH, 2, 7),
            (3, CONSTANTS_HASH, 1, 3),
        ]:
            with self.assertRaises(ValueError):
                p.observe(0x401, struct.pack("<QIIIBB10x", 9, 1, *wrong))

    def test_compact_stale_invalid_and_wrap(self):
        p = Peer(4)
        p.observe(0x6C4, struct.pack("<IBBBB", 1, 3, 7, 0x47, 0))
        p.observe(0x6F4, struct.pack("<Q", 3))
        for i in range(0x300, 0x304):
            p.observe(i, bytes(8))
        self.assertIsNone(p.result())

        def sample(t, seq, flags=13, delta=0, gyro=0, skew=2):
            p.observe(0x300, bytes(8))
            p.observe(0x301, struct.pack("<iHBB", 0, t, seq, flags))
            p.observe(0x303, struct.pack("<hhhH", 0, 0, gyro, (t + skew) % 65536))
            p.observe(0x302, struct.pack("<hhhBB", 0, 0, 0, flags, (seq + delta) % 256))

        for bad in (
            {"flags": 0},
            {"flags": 7},
            {"flags": 1},
            {"delta": 1},
            {"gyro": -32768},
            {"skew": -1},
        ):
            sample(10, 4)
            sample(30, 6, **bad)
            self.assertIsNone(p.result())
        sample(65520, 254)
        sample(65520, 254)
        self.assertIsNone(p.result())
        sample(4, 0)
        self.assertEqual(p.result().boot, 3)

    def test_faulted_imu_explicit_scope(self):
        with self.assertRaises(ValueError):
            Peer(2, failed_imu=True)
        p = Peer(4, failed_imu=True)
        with self.assertRaises(ValueError):
            p.observe(0x6C4, struct.pack("<IBBBB", 1, 3, 7, 0x47, 0))
        with self.assertRaises(ValueError):
            p.observe(0x6C4, struct.pack("<IBBBB", 1, 2, 6, 0, 1))
        p.observe(0x6C4, struct.pack("<IBBBB", 1, 3, 7, 0, 1))
        self.assertIsNone(p.result())
        p.observe(0x6F4, struct.pack("<Q", 99))
        self.assertEqual(p.result().version, 3)

    def test_motor_on_or_wrong_hello_is_rejected(self):
        class FakePort:
            in_waiting = 200

            def read(self, n):
                return self.raw

        port = FakePort()
        relay = Relay(port, 1, 123, 10)
        for tag, boot, epoch in [(0, 8, 0), (123, 0, 0), (123, 8, 1)]:
            port.raw = wire.encode(
                wire.HELLO, 1, wire.LAYOUT[wire.HELLO].pack(1, tag, CONSTANTS_HASH, boot, epoch)
            )
            with self.assertRaises(ValueError):
                relay.poll()
        relay.boot = 8
        for state, motor, flags in [(0, 1, 0), (5, 0, 0), (0, 0, 0x4000)]:
            port.raw = wire.encode(
                wire.STATE_FAST,
                2,
                wire.LAYOUT[wire.STATE_FAST].pack(100, *([0.0] * 6), state, 0, motor, flags, 0),
            )
            with self.assertRaises(ValueError):
                relay.poll()
        self.assertFalse(relay.active)

    def test_expired_status_cannot_send(self):
        relay = Relay(None, 1, 123, 10, clock=lambda: 1.0)
        relay.active = True
        relay.state_at = 0.5
        relay.heartbeat_at = 1.0
        with self.assertRaises(ValueError):
            relay.send(b"INFO", 1)


if __name__ == "__main__":
    unittest.main()
