"""No physical port is opened. Covers the CLI gates and application identity checks."""

import io
import json
import struct
import unittest
import zlib
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from tools.constants.robot_constants import CONSTANTS_HASH
from tools.link import dsd_link as wire

from . import __main__ as cli
from . import client, images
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


class DatedChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with redirect_stdout(io.StringIO()):
            cls.catalog = cli.audit(None)

    def test_reboot_cli(self):
        base = ["reboot-drive", "--unit", "1", "--robot-root", ".", "--motor-power-off"]
        expected = ["--expected", "ec29cbb6"]
        for args in (
            base, base[:-1] + expected, base[:3] + base[5:] + expected,
            [*base[:2], "4", *base[3:], *expected],
            base + expected + ["--confirm-sha256", "0" * 64],
        ):
            with self.subTest(args=args), redirect_stderr(io.StringIO()), patch.object(cli, "hardware") as hw:
                with self.assertRaises(SystemExit):
                    cli.main(args)
                hw.assert_not_called()

        def select(args, catalog):
            cli.select_relay(args, catalog)
            current, target = cli.select_images(args, catalog)
            self.assertEqual(current.tag, args.expected)
            self.assertIs(current, target)

        for via, allowed in (
            ([], {"3742ebea"}),
            (["--via-dev9"], {"ec29cbb6"}),
            (["--via-20261221"], {"ec29cbb6"}),
            (["--via-20261221-r2"], {"ec29cbb6"}),
            (["--via-20261221-r3"], {"ec29cbb6", "f5cd6423"}),
        ):
            for tag in ("3742ebea", "ec29cbb6", "f5cd6423", "cbc11e52", "deadbeef",
                        f"{self.catalog[images.DRIVE_DEV7_A].tag:08x}"):
                with (self.subTest(via=via, tag=tag), redirect_stderr(io.StringIO()),
                      patch.object(cli, "audit", return_value=self.catalog),
                      patch.object(cli, "hardware", select)):
                    self.assertEqual(cli.main(base + via + ["--expected", tag]), 0 if tag in allowed else 1)

    def test_frozen_wave3(self):
        for name, size, sha, normalized in (
            (cli.DRIVE_20261221_R2, 17852,
             "02e897e0e00cbf950dcdc9d0a09574b97d91b374780962eb61b1e76dbd942c57",
             "f5cd64236eb4d78cdc9a4b9520964ead6c120340a0624f3d62a7bafd1cedfae4"),
            (cli.CENTRAL_20261221_R3, 54760,
             "da1d1cb1bb5ff2c37b2c558c549794cb83acb0d8a490f54b697337e143bc105f",
             "9ad1b1b4c20b9b36357a12ee23afb133aecd0658b22a43b7787f6344339a2125"),
            (cli.DRIVE_20261221, 17852,
             "3a9284d375114ef2c4f2bff80673523b527e5bc7a2bd31dd63a0943d53b65fc8",
             "ec29cbb6343a9634e52cef491c48995dfa06fb5727849e90c46de77467efc27e"),
            (cli.ODOM_20261221, 16024,
             "623864bbceac1e436b5599115b44476bfbdf925a29b963dc3613c05b35154c8b",
             "e081dc9cbbabd0818b990efdf4939bad4180fbf9780977f54595417a408210a9"),
            (cli.CENTRAL_20261221, 54444,
             "3aefa9c30c8da145ebb5bc76801c32f813e6a345f33fb9cf6125525a94dc755a",
             "5244fbe763ff4c5320fc1368c7f056e9623d49a9603145559d8d7f8f27b834b5"),
            (cli.CENTRAL_20261221_R2, 54760,
             "2a9ee4bbc38602f04f39dc048e0c5da75ab30e8f373ce266f447ebcac5b3bbe2",
             "28fc6e69223981463c4425ae1ec00d500aca055db10d74229300777f7c3c6477"),
        ):
            image = self.catalog[name]
            self.assertEqual((len(image.data), cli.digest(image.data)), (size, sha))
            self.assertEqual(check_image(image.role, image.data, image.tag), normalized)

    def test_transition_matrix(self):
        c = self.catalog
        for unit in range(1, 5):
            old = c[cli.ODOM_DEV2 if unit == 4 else cli.DRIVE_DEV7_A]
            new = c[cli.ODOM_20261221 if unit == 4 else cli.DRIVE_20261221]
            other = c[cli.DRIVE_20261221 if unit == 4 else cli.ODOM_20261221]
            for name in (cli.CENTRAL_DEV9, cli.CENTRAL_20261221, cli.CENTRAL_20261221_R2):
                relay = c[name]
                dev9 = name == cli.CENTRAL_DEV9
                args = Namespace(unit=unit, via_dev9=dev9, via_20261221=name == cli.CENTRAL_20261221,
                                 via_20261221_r2=name == cli.CENTRAL_20261221_R2,
                                 via_r4=False, via_r8=False, action="identify")
                for peer in (old, new, other):
                    args.expected = peer.tag
                    if peer == other or (peer == old and not dev9):
                        self.assertRaises(ValueError, cli.select_relay, args, c)
                    else:
                        self.assertEqual(cli.select_relay(args, c), relay)
                        self.assertEqual(cli.select_images(args, c), (peer, peer))
                for action, source, target in (
                    ("install-20261221", old, new),
                    ("restore-20261220", new, old),
                    ("recover-20261221", None, new),
                ):
                    with self.subTest(unit=unit, relay=relay.release, action=action):
                        args.action = action
                        args.expected = source.tag if source else None
                        args.confirm_sha256 = cli.digest(target.data)
                        self.assertEqual(cli.select_relay(args, c), relay)
                        self.assertEqual(cli.select_images(args, c), (source, target))
                        for bad in (None, args.confirm_sha256[:12], cli.digest(other.data)):
                            args.confirm_sha256 = bad
                            self.assertRaises(ValueError, cli.select_images, args, c)
                        for tag in (None, old.tag, new.tag, other.tag, 1):
                            if tag != (source.tag if source else None):
                                args.expected = tag
                                self.assertRaises(ValueError, cli.select_relay, args, c)
                for args.action in ("install", "restore", "recover-v3", "restore-faulted-odom"):
                    self.assertRaises(ValueError, cli.select_relay, args, c)

    def test_pi_transition(self):
        c = dict(self.catalog)
        old = c[cli.DRIVE_20261221_R2]
        new = images.Image(cli.DRIVE_20261221_R3, "drive", 0x3b616b48, b"pi", False)
        c[new.release] = new
        c[cli.CENTRAL_20261221_R8] = object()
        for unit in (1, 2, 3):
            args = Namespace(unit=unit, via_20261221_r8=True, via_r4=False, via_r8=False,
                             action=cli.R8_ACTIONS[0], expected=old.tag, confirm_sha256=cli.digest(new.data))
            self.assertEqual(cli.select_images(args,c), (old,new))
            args.expected = new.tag
            self.assertRaises(ValueError, cli.select_images, args,c)
            args.action = cli.R8_ACTIONS[1]
            self.assertRaises(ValueError, cli.select_images, args,c)
            args.confirm_sha256 = cli.digest(old.data)
            self.assertEqual(cli.select_images(args,c), (new,old))
            args.unit = 4
            self.assertRaises(ValueError, cli.select_images, args,c)

    def test_r3_transitions(self):
        c = self.catalog
        old, new, odom = c[cli.DRIVE_20261221], c[cli.DRIVE_20261221_R2], c[cli.ODOM_20261221]
        for unit in range(1, 5):
            args = Namespace(unit=unit, via_20261221_r3=True, via_r4=False, via_r8=False, action="identify")
            for peer in (old, new, odom, c[cli.DRIVE_DEV7_A]):
                args.expected = peer.tag
                if peer in ((odom,) if unit == 4 else (old, new)):
                    self.assertEqual(cli.select_relay(args, c), c[cli.CENTRAL_20261221_R3])
                    self.assertEqual(cli.select_images(args, c), (peer, peer))
                else:
                    self.assertRaises(ValueError, cli.select_images, args, c)
            for action, source, target in (
                ("install-20261221-r2", old, new),
                ("restore-20261221-r1", new, old),
                ("recover-20261221-r2", None, new),
            ):
                args.action = action
                args.expected = source.tag if source else None
                args.confirm_sha256 = cli.digest(target.data)
                if unit == 4:
                    self.assertRaises(ValueError, cli.select_images, args, c)
                    continue
                self.assertEqual(cli.select_images(args, c), (source, target))
                args.confirm_sha256 = args.confirm_sha256[:12]
                self.assertRaises(ValueError, cli.select_images, args, c)
                args.expected = target.tag
                self.assertRaises(ValueError, cli.select_relay, args, c)

    def test_explicit_relay_required(self):
        for action in cli.ALL_DATED_ACTIONS:
            for flag in ("default", "via_r4", "via_r8"):
                args = Namespace(action=action, via_r4=flag == "via_r4", via_r8=flag == "via_r8")
                for select in (cli.select_relay, cli.select_images):
                    self.assertRaises(ValueError, select, args, self.catalog)
        with redirect_stderr(io.StringIO()), patch.object(cli, "hardware") as hw:
            for flag in ("--via-dev9", "--via-20261221", "--via-20261221-r2", "--via-20261221-r3",
                         "--via-yaw6r7fifo-h10j4b"):
                self.assertRaises(SystemExit, cli.main, ["verify", flag])
                for other in ("--via-r4", "--via-r8", "--via-dev9", "--via-20261221"):
                    if flag != other:
                        self.assertRaises(SystemExit, cli.main, ["identify", flag, other])
            hw.assert_not_called()

    def test_loader_exception_is_dev2_only(self):
        for name in (cli.ODOM_DEV2, cli.DRIVE_DEV7_A, cli.ODOM_20261221, cli.DRIVE_20261221):
            manifest = json.loads((images.RELEASES / name / "manifest.json").read_text())
            changes = {"constants_hash": "", "normalized_sha256": "", "build_id": ""}
            if name == cli.ODOM_DEV2:
                changes.update(hardware_profile="wrong")
            else:
                changes.update(application_only=False, resident_loader_sha256="wrong")
            for key, value in changes.items():
                with self.subTest(name=name, key=key), patch.object(
                    images.json, "loads", return_value={**manifest, key: value}
                ):
                    self.assertRaises(ValueError, read_image, name)


class Checks(unittest.TestCase):
    def test_r4_transition_is_explicit_and_restricted_to_odometry(self):
        with redirect_stdout(io.StringIO()):
            catalog = cli.audit(None)
        old = catalog[cli.ODOM_100HZ_R2].tag
        new = catalog[cli.ODOM].tag
        args = Namespace(unit=4, via_r4=False, via_r8=False, action="install", expected=old)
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
        for relay, partner, wrong in [(cli.CENTRAL_R7, r3, r4), (cli.CENTRAL_R8, r4, r3)]:
            self.assertIn(struct.pack("<I", partner.tag), catalog[relay].data)
            self.assertNotIn(struct.pack("<I", wrong.tag), catalog[relay].data)
        a = Namespace(unit=4, via_r4=False, via_r8=False, action="install-100hz-r4",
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
            patch.object(client, "nonce", return_value=22),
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

    def test_h10j4_release_and_rollback(self):
        self.check_j4_release(images.CENTRAL_YAW6_R7_FIFO_H10J4, images.CENTRAL_YAW6_R7_FIFO_H10)

    def test_h10j4b_release_and_rollback(self):
        self.check_j4_release(images.CENTRAL_YAW6_R7_FIFO_H10J4B, images.CENTRAL_YAW6_R7_FIFO_H10J4)

    def test_h10j4b_r8_release(self):
        catalog = {images.ODOM_20261221: read_image(images.ODOM_20261221)}
        cli.audit_yaw6_pair(catalog, r8=True)
        central = catalog[images.CENTRAL_YAW6_R8_FIFO_H10J4B]
        drive = catalog[images.DRIVE_R8]
        self.assertIn(central.tag, images.fullrate_tags())
        self.assertEqual(images.expected_tags()[central.tag], ("980fce1c", "e081dc9c"))
        for image, rollback in ((central, images.CENTRAL_YAW6_R7_FIFO_H10J4B), (drive, images.DRIVE_R7)):
            manifest = json.loads((images.RELEASES / image.release / "manifest.json").read_text())
            self.assertEqual(manifest["rollback_release"], rollback)
            artifact, = manifest["artifacts"].values()
            self.assertEqual(artifact["crc32"], f"{zlib.crc32(image.data):08x}")
            if image == central:
                self.assertEqual(manifest["required_peers"], {
                    "drive": images.DRIVE_R8, "odometry": images.ODOM_20261221,
                })
        # Compare the entire application including the defaults table.
        expected = bytearray(catalog[images.DRIVE_R7].data)
        struct.pack_into("<I", expected, 0x21c, drive.tag)
        self.assertEqual(struct.unpack_from("<f", expected, 20780)[0], 4000)
        struct.pack_into("<f", expected, 20780, 6000)
        self.assertEqual(drive.data, expected)

    def test_h10j4b_r8_can_actions(self):
        catalog = {images.ODOM_20261221: read_image(images.ODOM_20261221)}
        cli.audit_yaw6_pair(catalog, r8=True)
        relay = catalog[images.CENTRAL_YAW6_R7_FIFO_H10J4B]
        old, new = catalog[images.DRIVE_R7], catalog[images.DRIVE_R8]
        for unit in (1, 2, 3):
            for action, source, target in zip(cli.YAW6R7_ACTIONS, (old, new, None), (new, old, new)):
                with self.subTest(unit=unit, action=action):
                    args = Namespace(unit=unit, action=action, via_yaw6r7fifo_h10j4b=True,
                                     via_r4=False, via_r8=False, expected=source.tag if source else None,
                                     confirm_sha256=images.digest(target.data))
                    self.assertEqual(cli.select_relay(args, catalog), relay)
                    self.assertEqual(cli.select_images(args, catalog), (source, target))
                    for key, value in (("unit", 4), ("expected", target.tag), ("via_r8", True),
                                       ("confirm_sha256", "bad"), ("via_yaw6r7fifo_h10j4b", False)):
                        bad = Namespace(**{**vars(args), key: value})
                        self.assertRaises(ValueError, cli.select_images, bad, catalog)

    def test_h10j4b_r8_cli(self):
        old, new = read_image(images.DRIVE_R7), read_image(images.DRIVE_R8)
        for action, source, target in zip(cli.YAW6R7_ACTIONS, (old, new, None), (new, old, new)):
            argv = [action, "--via-yaw6r7fifo-h10j4b", "--unit", "2", "--robot-root", ".",
                    "--motor-power-off", "--confirm-sha256", images.digest(target.data)]
            if source:
                argv.extend(["--expected", f"{source.tag:08x}"])
            with patch.object(cli, "hardware") as hw, patch.object(cli, "audit", return_value={
                images.ODOM_20261221: read_image(images.ODOM_20261221),
            }):
                self.assertEqual(cli.main(argv), 0)
                hw.assert_called_once()
                self.assertEqual(cli.select_relay(*hw.call_args.args).tag, 0xf8d8338b)
                self.assertEqual(cli.select_images(*hw.call_args.args), (source, target))

    def check_j4_release(self, name, rollback):
        manifest = json.loads((images.RELEASES / name / "manifest.json").read_text())
        self.assertEqual(manifest["rollback_release"], rollback)
        self.assertEqual(manifest["required_peers"], {
            "drive": images.DRIVE_R7, "odometry": images.ODOM_20261221,
        })
        for release in (name, manifest["rollback_release"]):
            tag = read_image(release).tag
            self.assertEqual(images.expected_tags()[tag], ("487973be", "e081dc9c"))
            self.assertIn(tag, images.fullrate_tags())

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

    def test_drive_latched_fault(self):
        def state(flags=36, valid=1, boot=9, seq=1):
            return struct.pack("<16xQI28xHHI", boot, seq, flags, valid, 0x400)

        def hello(status=7, test=0, version=3, profile=CONSTANTS_HASH):
            return struct.pack("<QIIIBBHII", 9, 1, version, profile, 1, status, 0, test, 0)

        with self.assertRaises(ValueError):
            Peer(4, allow_latched_fault=True)
        with self.assertRaises(ValueError):
            Peer(1).observe(0x2B1, state())
        peer = Peer(1, allow_latched_fault=True)
        peer.observe(0x401, hello())
        peer.observe(0x2B1, state())
        peer.observe(0x2B1, state(seq=2))
        self.assertEqual(peer.result().errors, 0x400)
        for bad in (state(0), state(37), state(44), state(52), state(100), state(164),
                    state(valid=0), state(boot=0)):
            with self.assertRaises(ValueError):
                peer.observe(0x2B1, bad)
        for bad in (hello(3), hello(test=1), hello(profile=1), hello(0, version=2, profile=1)):
            with self.assertRaises(ValueError):
                peer.observe(0x401, bad)

    def test_reboot_drive(self):
        image = read_image(DRIVE)
        uid = bytes(range(12))
        for boot, errors, failure in ((10, 0, None), (9, 0, "counter"), (10, 0x400, "fault")):
            port, relay = opened_relay()
            events = {}

            def poll():
                port.now += 0.05
                relay.state_at = relay.heartbeat_at = port.now
                current, fault = (boot, errors) if "boot_sent" in events else (9, 0x400)
                hello = struct.pack("<QIIIBB10x", current, image.tag, 3, CONSTANTS_HASH, 1, 7)
                state = struct.pack("<16xQI28xHHI", current, round(port.now * 20), 36, 1, fault)
                relay.events.extend([(relay.request, 0x401, hello), (relay.request, 0x2B1, state)])

            def log(phase, **fields):
                events[phase] = fields

            with self.subTest(boot=boot, errors=errors), patch.object(relay, "poll", poll):
                if failure:
                    with self.assertRaisesRegex(ValueError, failure):
                        relay.reboot_drive(image, uid, log)
                    self.assertNotIn("rebooted", events)
                else:
                    result = relay.reboot_drive(image, uid, log)
                    self.assertEqual((result.boot, result.errors), (10, 0))
                    self.assertEqual(list(events), ["old_hello", "boot_sent", "rebooted"])
                self.assertEqual(events["old_hello"]["errors"], 0x400)
                [packet] = [row[-1] for row in port.sent if row[-2] == wire.MAINT_TRANSFER]
                op, session, arg, payload, marker = REQUEST.unpack(packet)
                self.assertTrue(session)
                self.assertEqual((op, arg, payload, marker), (b"BOOT", 0, uid.ljust(16, b"\0"), b"UPD1"))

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
