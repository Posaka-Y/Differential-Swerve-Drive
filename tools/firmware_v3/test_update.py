"""No physical port is opened. Covers the CLI gates and application identity checks."""

import io
import struct
import unittest
import zlib
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
from pathlib import Path

from tools.constants.robot_constants import CONSTANTS_HASH
from tools.link import dsd_link as wire

from . import __main__ as cli
from .client import REPLY, REQUEST, Peer, Relay
from .images import DRIVE, LEGACY_ODOM, ODOM, check_image, read_image


class MemoryPort:
    """Exchange encoded host-bin frames using a synthetic clock."""

    def __init__(self):
        self.now = 0.0
        self.sent = []
        self.raw = bytearray()

    @property
    def in_waiting(self):
        return len(self.raw)

    def write(self, data):
        frame = wire.decode(data)
        self.sent.append(wire.MAINT_REQ.unpack(frame.payload))
        return len(data)

    def read(self, n):
        self.now += 0.01
        result = bytes(self.raw[:n])
        del self.raw[:n]
        return result

    def reply(self, *, key=11, request=2, unit=1, session=22, op=b"INFO", uid=bytes(range(12))):
        ack = REPLY.pack(b"UPA1", session, op, 0, 1, uid)
        header = wire.MAINT_EVENT.pack(123, key, request, 0x5D1, unit, len(ack))
        self.raw.extend(wire.encode(wire.CAN_MAINT_RX, 1, header + ack))


def opened_relay():
    port = MemoryPort()
    relay = Relay(port, 1, 123, 10, clock=lambda: port.now)
    relay.active = True
    relay.key, relay.request, relay.boot = 11, 1, 8
    relay.keep_at = 0.2
    relay.state_at = relay.heartbeat_at = 0.0
    return port, relay


class Checks(unittest.TestCase):
    def test_r4_transition_is_explicit_and_restricted_to_odometry(self):
        with redirect_stdout(io.StringIO()):
            catalog = cli.audit(None)
        old = catalog[cli.ODOM_100HZ_R2].tag
        new = catalog[cli.ODOM].tag
        args = Namespace(unit=4, via_r4=False, via_r8=False, via_r10=False, via_r11=False, action="install", expected=old)
        self.assertEqual(cli.select_relay(args, catalog).release, cli.CENTRAL)
        args.via_r4 = True
        for op, tag in [("install", old), ("identify", old), ("identify", new)]:
            args.action, args.expected = op, tag
            self.assertEqual(cli.select_relay(args, catalog).release, cli.CENTRAL_R4)
        for unit, op, tag in [(1, "install", old), (4, "restore", new), (4, "install", new),
                              (4, "identify", 1), (4, "recover-v3", None)]:
            args.unit, args.action, args.expected = unit, op, tag
            with self.assertRaisesRegex(ValueError, "via-r4"):
                cli.select_relay(args, catalog)

    def test_candidate_pair_is_explicit_and_preserves_deployed_defaults(self):
        with redirect_stdout(io.StringIO()):
            catalog = cli.audit(None)
        r3, r4 = catalog[cli.ODOM_100HZ_R3], catalog[cli.ODOM_100HZ_R4]
        self.assertEqual((cli.CENTRAL, cli.ODOM), (cli.CENTRAL_R7, cli.ODOM_100HZ_R3))
        for relay, partner, wrong in [(cli.CENTRAL_R7, r3, r4), (cli.CENTRAL_R8, r4, r3),
                                      (cli.CENTRAL_R9, r3, r4)]:
            self.assertIn(struct.pack("<I", partner.tag), catalog[relay].data)
            self.assertNotIn(struct.pack("<I", wrong.tag), catalog[relay].data)
        a = Namespace(unit=4, via_r4=False, via_r8=False, via_r10=False, via_r11=False, action="install-100hz-r4",
                      expected=r3.tag, confirm_sha256=cli.digest(r4.data))
        self.assertEqual(cli.select_relay(a, catalog).release, cli.CENTRAL_R7)
        self.assertEqual(cli.select_images(a, catalog), (r3, r4))
        for unit, tag, via_r4, via_r8 in [(1, r3.tag, False, False), (4, r4.tag, False, False),
                                          (4, r3.tag, True, False), (4, r3.tag, False, True)]:
            bad = Namespace(**dict(vars(a), unit=unit, expected=tag, via_r4=via_r4, via_r8=via_r8))
            with self.assertRaises(ValueError):
                cli.select_relay(bad, catalog)
        a.action = "install"
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            cli.select_images(a, catalog)  # the default cannot select the candidate
        a.action, a.expected = "restore-100hz-r3", r4.tag
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            cli.select_images(a, catalog)
        a.confirm_sha256 = cli.digest(r3.data)
        for via_r8, relay in [(False, cli.CENTRAL_R7), (True, cli.CENTRAL_R8)]:
            a.via_r8 = via_r8
            self.assertEqual(cli.select_relay(a, catalog).release, relay)
            self.assertEqual(cli.select_images(a, catalog), (r4, r3))
        a.action = "identify"
        for unit in (1, 2, 3, 4):
            peer = r4 if unit == 4 else catalog[DRIVE]
            a.unit, a.expected = unit, peer.tag
            self.assertEqual(cli.select_relay(a, catalog).release, cli.CENTRAL_R8)
            self.assertEqual(cli.select_images(a, catalog), (peer, peer))
        a.expected = r3.tag
        with self.assertRaises(ValueError):
            cli.select_relay(a, catalog)

    def test_drive_transition_and_identification(self):
        with redirect_stdout(io.StringIO()):
            catalog = cli.audit(None)
        old, new = catalog[DRIVE], catalog[cli.DRIVE_R2]
        self.assertEqual((old.tag, new.tag), (0x3742ebea, 0xce277259))
        self.assertEqual(catalog[cli.CENTRAL_R11].tag, 0x43881433)
        self.assertEqual(catalog[cli.CENTRAL_R10].tag, 0x33bb37fb)
        self.assertNotIn(struct.pack("<I", catalog[cli.ODOM_100HZ_R4].tag), catalog[cli.CENTRAL_R10].data)

        def select(action, unit, source, target, **flags):
            options = dict(via_r4=False, via_r8=False, via_r10=False, via_r11=False)
            options.update(flags)
            args = Namespace(action=action, unit=unit, expected=source.tag if source else None,
                             confirm_sha256=cli.digest(target.data), **options)
            return cli.select_relay(args, catalog).release, cli.select_images(args, catalog)

        for unit in (1, 2, 3):
            for op, src, dst in (("install-drive-r2", old, new), ("restore-drive-r1", new, old)):
                self.assertEqual(select(op, unit, src, dst), (cli.CENTRAL_R7, (src, dst)))
                for bad in ((4, src, dst), (unit, dst, dst), (unit, src, src), (unit, None, dst)):
                    with self.assertRaises(ValueError):
                        select(op, *bad)
                for flag in ("via_r4", "via_r8", "via_r10", "via_r11"):
                    with self.assertRaises(ValueError):
                        select(op, unit, src, dst, **{flag: True})
                self.assertEqual(select("identify", unit, src, src), (cli.CENTRAL_R7, (src, src)))
            self.assertEqual(select("recover-v3", unit, None, old)[1][1], old)
            for op, src, dst in (("install", old, new), ("recover-v3", None, new), ("install", new, old)):
                with self.assertRaises(ValueError):
                    select(op, unit, src, dst)
        for unit in range(1, 5):
            peer = new if unit < 4 else catalog[cli.ODOM]
            self.assertEqual(select("identify", unit, peer, peer, via_r11=True),
                             (cli.CENTRAL_R11, (peer, peer)))
            with self.assertRaises(ValueError):
                select("identify", unit, old, old, via_r11=True)
            self.assertEqual(select("identify", unit, peer, peer, via_r10=True),
                             (cli.CENTRAL_R10, (peer, peer)))
            with self.assertRaises(ValueError):
                select("identify", unit, old, old, via_r10=True)

    def test_legacy_pose_crc_and_generation(self):
        peer = Peer(4)
        peer.observe(0x6C4, struct.pack("<IBBBB", 0x378CF82F, 2, 6, 0x47, 0))

        def block(boot):
            raw = struct.pack("<BBHQIQII32x", 2, 1, 32, boot, 9, 1000, 1, 6)
            return raw + struct.pack("<I", zlib.crc32(raw))

        data = block(128)
        peer.observe(0x304, data[:8])
        peer.observe(0x304, data[:-1] + bytes([data[-1] ^ 1]))
        self.assertIsNone(peer.result())
        peer.observe(0x304, data)
        self.assertEqual(peer.result().boot, 128)
        with self.assertRaises(ValueError):
            peer.observe(0x304, block(129))

    def test_recovery_wrong_loader_uid_stops_before_begin(self):
        port, relay = opened_relay()
        port.reply(uid=b"x" * 12)
        with (
            patch("tools.firmware_v3.client.nonce", return_value=22),
            self.assertRaisesRegex(ValueError, "loader UID mismatch"),
        ):
            relay.install(read_image(DRIVE), bytes(range(12)), None, self.fail)
        self.assertEqual([REQUEST.unpack(m[-1])[0] for m in port.sent], [b"INFO"])

    def test_exchange_ignores_stale_request_other_nonce_and_wrong_opcode(self):
        port, relay = opened_relay()
        port.reply(request=1)
        port.reply(session=21)
        port.reply(op=b"DONE")
        with self.assertRaisesRegex(TimeoutError, "INFO ACK timeout"):
            relay.exchange(b"INFO", 22, bytes(range(12)), expected=1, waits=(0.05,))
        port.reply(request=3)
        relay.exchange(b"INFO", 22, bytes(range(12)), expected=1, waits=(0.05,))

    def test_reply_wrong_relay_key_unit_or_future_request_stops_exchange(self):
        for mismatch in ({"key": 10}, {"unit": 2}, {"request": 3}):
            with self.subTest(mismatch=mismatch):
                port, relay = opened_relay()
                port.reply(**mismatch)
                with self.assertRaisesRegex(ValueError, "wrong maintenance session"):
                    relay.exchange(b"INFO", 22, bytes(range(12)), expected=1)
                self.assertEqual(len(port.sent), 1)

    def test_fault_recovery_wrong_source_or_target_never_sends(self):
        old, new = read_image(LEGACY_ODOM), read_image(ODOM)
        for source, target in ((old, new), (new, new), (None, old), (old, old)):
            port, relay = opened_relay()
            relay.unit = 4
            with self.assertRaisesRegex(ValueError, "fault recovery requires"):
                relay.install(target, bytes(range(12)), source, self.fail, failed_imu=True)
            self.assertEqual(port.sent, [])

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
            ["verify", "--via-r4"],
            ["verify", "--via-r8"],
            ["verify", "--via-r10"],
            ["verify", "--via-r11"],
            ["install-100hz-r4", "--unit", "4", "--robot-root", ".", "--motor-power-off"],
            ["restore-100hz-r3", "--unit", "4", "--robot-root", ".", "--expected", "aabbccdd"],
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

    def test_idle_timeout_does_not_block_update(self):
        p = Peer(1)
        p.observe(0x401, struct.pack("<QIIIBB10x", 9, 123, 3, CONSTANTS_HASH, 1, 7))
        data = bytearray(64)
        for seq in (1, 2):
            struct.pack_into("<QI", data, 16, 9, seq)
            struct.pack_into("<HHI", data, 56, 36 | 64, 1, 1 << 10)
            p.observe(0x2B1, data)
        self.assertEqual(p.result().tag, 123)
        struct.pack_into("<HHI", data, 56, 37, 1, 1 << 10)
        with self.assertRaises(ValueError):
            p.observe(0x2B1, data)

    def test_independent_development_target(self):
        for unit, name in ((1, cli.DRIVE_R2), (4, cli.ODOM)):
            released = read_image(name)
            a = Namespace(unit=unit, via_dev=1, expected=0x1234, action="install", dev_bin=Path("fixture"),
                          confirm_sha256=cli.digest(released.data))
            with patch.object(Path, "read_bytes", return_value=released.data):
                before, target = cli.select_images(a, {})
                self.assertEqual((before.tag, target.tag), (0x1234, released.tag))
                with self.assertRaises(ValueError):
                    cli.local_application(5-unit, a.dev_bin)
                a.confirm_sha256 = "wrong"
                with self.assertRaises(ValueError):
                    cli.select_images(a, {})

    def test_drive_output_and_version(self):
        for flags in (0, 37, 44, 52, 164):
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
        for tag, boot, epoch in [(0, 8, 0), (123, 0, 0)]:
            port.raw = wire.encode(
                wire.HELLO, 1, wire.LAYOUT[wire.HELLO].pack(1, tag, CONSTANTS_HASH, boot, epoch)
            )
            with self.assertRaises(ValueError):
                relay.poll()
        port.raw = wire.encode(wire.HELLO, 1, wire.LAYOUT[wire.HELLO].pack(1, 123, CONSTANTS_HASH, 8, 1))
        relay.poll()
        self.assertEqual(relay.boot, 8)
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
