"""Offline wire, wrap, export and loss checks for the standard capture."""
import contextlib
import io
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import ob_demo
from tools.current_size import records
from tools.fullrate.capture import Capture
from tools.fullrate.trace import command, unwrap
from tools.fullrate.usb_mcap import export, indexed
from tools.link import dsd_link as link
from tools.usb_margin import reads


class TraceTests(unittest.TestCase):
    def test_tick_layout(self):
        for kind, size, stride in ((0x91,200,48),(0x95,128,32)):
            data=bytearray(size)
            base=size-3*stride
            struct.pack_into("<QQI",data,0,555,8,65536)
            struct.pack_into("4B",data,base-4,7,1,1,2)
            for i in range(3):
                offset=base+stride*i
                struct.pack_into("<5i",data,offset,i,-2,3,-4,5)
                struct.pack_into("<I",data,offset+(24 if kind==0x91 else 20),65535)
            outer=link.Packet(link.TRACE_GROUP,1,bytes([kind,size])+data,0)
            row=command(*next(records(outer)))
            self.assertEqual(row[:4],(555,8,65536,2))
            self.assertEqual(row[4][2],(2,-2,3,-4,5,65535))
            data[base-4]=3
            with self.assertRaises(ValueError):
                command(kind,data)
        self.assertEqual(unwrap(65535,0),65536)
        self.assertEqual(unwrap(131073,1),131073)
        with self.assertRaises(ValueError):
            unwrap(90,89)

    def test_mcap(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            data=[(1000,b"\x00abc"),(2000,b"def"),(40_000_000,b"end")]
            c=Capture(p)
            c.binding=(3,5)
            for ns,b in data:
                c.feed(b,ns)
            c.close()
            self.assertEqual(list(indexed(p)),data)
            self.assertEqual(list(reads(export(p))),data)
            with self.assertRaises(FileExistsError):
                export(p)
            (p/"fullrate.usb").write_bytes(b"cut")
            with self.assertRaises(ValueError):
                list(indexed(p))

    def test_dated_images_and_rollback(self):
        from types import SimpleNamespace
        from tools.firmware_v3 import __main__ as cli, images
        old=images.Image(cli.DRIVE_20261221_R4,"drive",0x6c84ad27,b"old",False)
        new=images.Image(cli.DRIVE_20261221_R5,"drive",0xc4144fb8,b"new",False)
        cat={old.release:old,new.release:new,cli.CENTRAL_20261221_R11:object(),
             cli.ODOM_20261221:object()}
        args=SimpleNamespace(unit=1,via_20261221_r11=True,via_r4=False,via_r8=False,
                             expected=old.tag,action=cli.R11_ACTIONS[0],
                             confirm_sha256=images.digest(new.data))
        self.assertEqual(cli.select_images(args,cat),(old,new))
        args.expected=new.tag
        self.assertRaises(ValueError,cli.select_images,args,cat)
        args.action=cli.R11_ACTIONS[1]
        self.assertRaises(ValueError,cli.select_images,args,cat)
        args.confirm_sha256=images.digest(old.data)
        self.assertEqual(cli.select_images(args,cat),(new,old))
        args.unit=4
        self.assertRaises(ValueError,cli.select_images,args,cat)

    def test_yaw6_relay_and_rollback(self):
        from tools.firmware_v3 import __main__ as cli
        for r7, actions, flag, tags in (
            (False, cli.YAW6_ACTIONS, "via_yaw6", (0xd907aa09, 0x6c341bc2, 0xc4144fb8, 0xdf06af88)),
            (True, cli.YAW6R6_ACTIONS, "via_yaw6r6", (0x6c341bc2, 0x9af64f34, 0xdf06af88, 0x487973be)),
        ):
            with self.subTest(relay=flag):
                self.check_relay_pair(r7, actions, flag, tags)

    def check_relay_pair(self, r7, actions, flag, tags):
        from types import SimpleNamespace
        from tools.firmware_v3 import __main__ as cli, images
        cat = {images.ODOM_20261221: images.read_image(images.ODOM_20261221)}
        cli.audit_yaw6_pair(cat, r7=r7)
        old, new = (cat[images.DRIVE_R6], cat[images.DRIVE_R7]) if r7 else (
            cat[images.DRIVE_20261221_R5], cat[images.DRIVE_R6])
        original = cat[images.CENTRAL_YAW6_R6 if r7 else images.CENTRAL_YAW6]
        candidate = cat[images.CENTRAL_YAW6_R7 if r7 else images.CENTRAL_YAW6_R6]
        self.assertEqual((original.tag, candidate.tag, old.tag, new.tag), tags)
        self.assertEqual([i for i, (a, b) in enumerate(zip(original.data, candidate.data)) if a != b],
                         [*range(59436, 59440), *range(59444, 59448)])
        self.assertEqual(images.expected_tags()[candidate.tag],
                         (f"{new.tag:08x}", "e081dc9c"))
        for action, source, target in zip(actions, (old, new, None), (new, old, new)):
            args = SimpleNamespace(unit=1, via_r4=False, via_r8=False,
                                   expected=source.tag if source else None, action=action,
                                   confirm_sha256=images.digest(target.data), **{flag: True})
            self.assertEqual(cli.select_relay(args, cat), original)
            self.assertEqual(cli.select_images(args, cat), (source, target))
            for key, value in (("unit", 4), ("expected", target.tag),
                               ("confirm_sha256", "invalid"), (flag, False)):
                bad = SimpleNamespace(**{**vars(args), key: value})
                self.assertRaises(ValueError, cli.select_images, bad, cat)

    def test_capture_options(self):
        for version in ("--v3-20261221-r9", "--v3-20261221-r10"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                ob_demo.main(["turn-lift", "--rotation-authorized", version, "--fullrate", "--start-windows"])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ob_demo.main(["turn-lift", "--rotation-authorized", "--v3-20261221-r9", "--fullrate"])
        args=["turn-lift","--rotation-authorized","--v3-20261221-r11"]
        with patch.object(ob_demo,"operate",return_value=0) as run:
            self.assertEqual(ob_demo.main(args+["--start-windows"]),0)
            self.assertTrue(run.call_args.args[0].start_windows)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                ob_demo.main(args+["--start-windows","--no-fullrate"])
