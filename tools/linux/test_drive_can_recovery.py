"""Exercise the SWD command plans against a private in-memory flash, never a probe."""
import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import drive_can_update as host

FW = host.ROOT / 'firmware'
REL = FW / 'releases/drive-can-maintenance-dev16'
spec = importlib.util.spec_from_file_location('installer', FW/'scripts/install-drive-can-loader.py')
sw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sw)
UID = bytes(range(12))


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.old = sw.legacy_image(FW/'releases/drive-rc-steer-ff-20261210')
        self.flash = bytearray(self.old.ljust(sw.FLASH_BYTES, b'\xff'))
        self.flash[-6144:] = b'J'*4096 + b'C'*2048
        self.calls = []
        self.writes = []
        self.corrupt = False
        self.interrupt = False
        self.patcher = patch.object(sw, 'ocd', self.ocd)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def ocd(self, commands, out, name, robot_root):
        self.calls.append(name)
        if name == 'backup':
            self.source = out
            for key, data in dict(uid=UID, chip=(0x469).to_bytes(4,'little'),
                                  size=b'\x00\x02', options=bytes.fromhex('aa004100'),
                                  dip=(~(1<<6) & 0xffffffff).to_bytes(4,'little'),
                                  before=self.flash).items():
                (out/(key+'.bin')).write_bytes(data)
            return
        self.assertEqual(commands[2:7], sw.identity_guard(UID))
        for cmd in commands[7:]:
            op, *args = cmd.split()
            if op == 'verify_image':
                data = (out/args[0]).read_bytes()
                self.assertEqual(args[1:], ['0x8000000','bin'])
                self.assertEqual(data, self.flash[:len(data)])
            elif op == 'dump_image':
                self.assertEqual(args[1:], ['0x8000000','524288'])
                (out/args[0]).write_bytes(self.flash)
            elif op == 'flash' and args[0] == 'erase_address':
                self.assertEqual(args[1:], ['0x807e000','2048'])
                self.flash[-8192:-6144] = b'\xff'*2048
            elif op == 'flash':
                self.assertEqual(args[:2], ['write_image','erase'])
                self.assertEqual(args[3:], ['0x8000000','bin'])
                data = (out/args[2]).read_bytes()
                self.writes.append(len(data))
                self.assertLessEqual(len(data),6144)
                self.flash[:6144] = b'\xff'*6144
                if self.interrupt:
                    self.flash[:16] = data[:16]
                    raise OSError('interrupted')
                self.flash[:len(data)] = data
                if self.corrupt:
                    self.flash[-1] ^= 1
            else:
                self.assertEqual((name,cmd), ('start','reset run'))

    def cli(self, *args):
        argv = ['install',str(REL),'--robot-root',str(self.root),'--unit','1',
                '--motor-power-off',*args]
        with patch.object(sys,'argv',argv), contextlib.redirect_stdout(io.StringIO()):
            sw.main()

    def install(self):
        self.cli('--install-uid', UID.hex())

    def restore(self, uid=UID):
        self.cli('--restore-from',str(self.source),'--restore-uid',uid.hex())

    def test_restore_keeps_current_bank2_and_does_not_restart(self):
        self.install()
        self.flash[sw.APP-sw.BASE:] = b'N'*(sw.FLASH_BYTES//2)
        self.calls.clear()
        self.cli('--restore-from',str(self.source))
        self.assertFalse(self.calls)
        self.restore()
        self.assertEqual(self.calls, ['inspect','restore'])
        self.assertTrue(self.flash.startswith(self.old))
        self.assertEqual(self.flash[sw.APP-sw.BASE:], b'N'*(sw.FLASH_BYTES//2))
        self.restore()
        self.assertEqual(self.writes,[4344,6144])

    def test_interrupted_install_and_interrupted_restore(self):
        self.interrupt = True
        with self.assertRaises(OSError):
            self.install()
        with self.assertRaises(OSError):
            self.restore()
        self.interrupt = False
        self.restore()
        self.assertTrue(self.flash.startswith(self.old))
        self.assertNotIn('start',self.calls)

    def test_reject_wrong_identity_or_corrupt_backup_offline(self):
        self.install()
        self.calls.clear()
        with self.assertRaises(ValueError):
            self.restore(bytes(12))
        (self.source/'before.bin').write_bytes(bytes(sw.FLASH_BYTES))
        with self.assertRaises(ValueError):
            self.restore()
        self.assertFalse(self.calls)

    def test_reject_other_firmware(self):
        self.flash[256] ^= 1
        with self.assertRaises(SystemExit):
            self.install()
        self.assertFalse(self.writes)

    def test_reject_unexpected_change_outside_loader(self):
        self.install()
        self.flash[6144] ^= 1
        with self.assertRaises(ValueError):
            self.restore()
        self.assertEqual(self.writes,[4344])

    def test_detect_collateral_damage(self):
        self.install()
        self.corrupt = True
        with self.assertRaisesRegex(RuntimeError,'readback'):
            self.restore()
        self.assertEqual(self.calls[-1],'restore')


if __name__ == '__main__':
    unittest.main()
