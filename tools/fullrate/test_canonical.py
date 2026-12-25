"""Full-rate USB spool and end-to-end integrity checks. No hardware."""
import contextlib
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest

from unittest.mock import patch
from tools import ob_demo
from tools.fullrate.capture import Capture
from tools.fullrate.decode import analyze
from tools.link import dsd_link as link
from tools.firmware_v3 import __main__ as cli
from tools.firmware_v3 import images
from types import SimpleNamespace


class Canonical(unittest.TestCase):
    def test_roundtrip_and_loss(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            folder = Path(tmp)
            with capture_context(folder) as log:
                for unit in range(1, 4):
                    row = struct.pack("<BIHH6h2H7x", 129, 3, 1, 0x8403, 7, -8, 9, -10, 11, -12, 13, 14)
                    for payload in (row, struct.pack("<6I", 240, 1, 3, 0, 0, 1)):
                        raw = struct.pack("<QHB", 9000, 0x5e0 + unit, len(payload)) + payload
                        log.feed(link.encode(link.TRACE_CAN, unit, raw))
            self.assertTrue(analyze(folder))
            metadata = folder / "fullrate_capture.json"
            capture = json.loads(metadata.read_text())
            for tag, complete in (("e70bf3c6", False), ("abcdef12", False), ("23bc4eee", True)):
                metadata.write_text(json.dumps(dict(capture, central_tag=tag)))
                self.assertEqual(analyze(folder), complete)  # No TRACE_STATUS in this fixture.
            self.assertIn("7,-8,9,-10,11,-12,13,14", (folder / "motor_3.csv").read_text())
            with self.assertRaises(FileExistsError):
                Capture(folder)
            raw = folder / "fullrate.usb"
            raw.write_bytes(raw.read_bytes()[:-1])
            self.assertFalse(analyze(folder))

    def test_current_and_candidate_tags(self):
        with patch.object(images, "candidate_central", return_value=SimpleNamespace(tag=0xabcdef12)), \
                patch.object(images, "read_current_release_ids") as current:
            current.return_value = (images.CENTRAL_20261221_R9, "", "")
            self.assertEqual(images.fullrate_tags(), {
                images.R10_TAG, images.R11_TAG, 0xa51f4fca, 0xabcdef12,
                0x8a5cfc23, 0xd8e81b2b, 0x165e5bc5, 0xd907aa09,
                0x6c341bc2, 0x5d8efb4a, 0x7f64ec67, 0x9af64f34,
                0x7eb7cb37, 0x34fda41c, 0x96a79b99, 0xf8d8338b, 0x53ebb5b6,
            })
            current.return_value = ("new-central", "", "")
            with patch.object(images, "read_image", return_value=SimpleNamespace(role="central", tag=42)):
                self.assertIn(42, images.fullrate_tags())

    def test_registered_central_without_bins(self):
        names = ("central-v3-can-relay-20261222-r14", "drive-test", "odom-test")
        with tempfile.TemporaryDirectory() as tmp, patch.object(images, "RELEASES", Path(tmp)), \
                patch.object(images, "candidate_central", side_effect=FileNotFoundError):
            roles = {}
            for role, name, tag in zip(("central", "drive", "odometry"), names,
                                       ("1234abcd", "c4144fb8", "e081dc9c")):
                roles[role] = dict(release_id=name)
                folder = Path(tmp) / name
                folder.mkdir()
                (folder / "manifest.json").write_text(json.dumps(dict(
                    release_id=name, role=role, embedded_build_tag=tag)))
            (Path(tmp) / "CURRENT.json").write_text(json.dumps(dict(roles=roles)))
            self.assertIn(0x1234abcd, images.fullrate_tags())
            self.assertEqual(images.expected_tags()[0x1234abcd], ("c4144fb8", "e081dc9c"))

    def test_capture_defaults(self):
        with patch.object(ob_demo, "operate", return_value=0) as run:
            for mode, enabled in (("check", False), ("turn-power", False), ("turn-lift", True)):
                args = [mode, "--v3-20261221-r10"]
                if mode != "check":
                    args.append("--rotation-authorized")
                self.assertEqual(ob_demo.main(args), 0)
                self.assertIs(run.call_args.args[0].fullrate, enabled)
            self.assertEqual(ob_demo.main(args + ["--no-fullrate"]), 0)
            self.assertFalse(run.call_args.args[0].fullrate)

    def test_relay_binding(self):
        with contextlib.redirect_stdout(io.StringIO()):
            c = cli.audit(None)
        for release, tag in ((images.DRIVE_20261221_R4, 0x6c84ad27),
                             (images.DRIVE_20261221_R3, 0x3b616b48)):
            c[release] = images.Image(release, "drive", tag, release.encode(), False)
        c[images.CENTRAL_20261221_R10] = object()
        previous, target = c[images.DRIVE_20261221_R3], c[images.DRIVE_20261221_R4]
        args = SimpleNamespace(via_20261221_r10=True, via_r4=False, via_r8=False,
                               action=cli.R10_ACTIONS[0], expected=previous.tag,
                               confirm_sha256=images.digest(target.data), unit=1)
        self.assertEqual(cli.select_images(args, c), (previous, target))
        args.unit = 4
        self.assertRaises(ValueError, cli.select_images, args, c)
        args.unit = 2
        args.confirm_sha256 = images.digest(previous.data)
        self.assertRaises(ValueError, cli.select_images, args, c)
        args.action, args.expected = cli.R10_ACTIONS[1], target.tag
        self.assertEqual(cli.select_images(args, c), (target, previous))


@contextlib.contextmanager
def capture_context(folder):
    log = Capture(folder)
    log.binding = (1, 2)
    try:
        yield log
    finally:
        log.close()
