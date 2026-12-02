import io
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import central_v2_restart as restart


DFU_SERIAL = "0123456789AB"
CENTRAL_PATH = "1-2.3"
OTHER_PATH = "1-2.4"


class RestartTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.ttys = root / "tty"
        self.usb = root / "usb"
        self.log = root / "restart-leave.log"
        self.ttys.mkdir()
        self.usb.mkdir()
        self.add_cdc(CENTRAL_PATH, 0, "4")
        self.events = []
        self.now = 0
        self.motor_en = 0
        self.motor_en_after_reboot = 0
        self.dfu_path = CENTRAL_PATH
        self.dfu_serial = DFU_SERIAL
        self.return_path = CENTRAL_PATH
        self.busy = False
        self.short_write = False
        self.delayed_serial = False
        self.bad_executable = False

        replacements = {
            "TTY_CLASS": self.ttys,
            "USB_DEVICES": self.usb,
            "serial": SimpleNamespace(Serial=self.open_serial, SerialException=OSError),
            "subprocess": SimpleNamespace(run=self.run_dfu, SubprocessError=subprocess.SubprocessError),
            "time": SimpleNamespace(monotonic=lambda: self.now, sleep=self.sleep),
        }
        patcher = patch.multiple(restart, **replacements)
        patcher.start()
        self.addCleanup(patcher.stop)
        output = patch("sys.stdout", io.StringIO())
        output.start()
        self.addCleanup(output.stop)

    def set_usb(self, usb_path, ids, devnum):
        device = self.usb / usb_path
        device.mkdir(exist_ok=True)
        for name, value in dict(idVendor=ids[0], idProduct=ids[1], devnum=devnum).items():
            (device / name).write_text(value)
        return device

    def add_cdc(self, usb_path, tty_num, devnum):
        device = self.set_usb(usb_path, restart.APP_USB_ID, devnum)
        (device / "product").write_text(restart.APP_PRODUCT)
        interface = device / "interface"
        interface.mkdir(exist_ok=True)
        tty = self.ttys / f"ttyACM{tty_num}"
        tty.mkdir()
        (tty / "device").symlink_to(interface)

    def sleep(self, seconds):
        self.now += seconds
        if self.delayed_serial:
            (self.usb / self.dfu_path / "serial").write_text(self.dfu_serial)
            self.delayed_serial = False

    def open_serial(self, port, baudrate, **options):
        self.assertEqual(baudrate, 115200)
        self.assertTrue(options["exclusive"])
        self.events.append(port)
        status = self.motor_en if port == "/dev/ttyACM0" else self.motor_en_after_reboot
        return FakeSerial(self, status)

    def run_dfu(self, args, **options):
        if args == ["dfu-util", "--version"]:
            self.events.append("version")
            if self.bad_executable:
                raise subprocess.CalledProcessError(126, args)
            return
        self.assertEqual(args, ["dfu-util", "-d", "0483:df11", "-p", CENTRAL_PATH,
                                "-S", DFU_SERIAL, "-a", "0", "-s", "0x08000000:leave"])
        self.events.append("leave")
        if self.busy and self.events.count("leave") == 1:
            return 1
        if "/dev/ttyACM1" not in self.events and not (self.ttys / "ttyACM1").exists():
            self.add_cdc(self.return_path, 1, "6")
        return 0

    def restart(self):
        restart.restart("dfu-util", self.log, DFU_SERIAL)

    def test_same_port_returns_stopped(self):
        self.restart()
        self.assertEqual(self.events, ["version", "/dev/ttyACM0", "reboot", "leave", "/dev/ttyACM1"])

    def test_bootloader_busy_is_retried(self):
        self.busy = True
        self.restart()
        self.assertEqual(self.events.count("leave"), 2)

    def test_delayed_dfu_serial_is_retried(self):
        self.delayed_serial = True
        self.restart()
        self.assertGreater(self.now, 0)
        self.assertEqual(self.events.count("leave"), 1)

    def test_wrong_dfu_serial_is_rejected(self):
        self.dfu_serial = "FFFFFFFFFFFF"
        with self.assertRaisesRegex(SystemExit, "シリアルが設定と一致しません"):
            self.restart()
        self.assertNotIn("leave", self.events)

    def test_other_usb_port_dfu_is_ignored(self):
        self.dfu_path = OTHER_PATH
        with self.assertRaisesRegex(SystemExit, "同じUSBポートで中央V2のDFUを確認できません"):
            self.restart()
        self.assertNotIn("leave", self.events)

    def test_other_usb_port_cdc_is_ignored(self):
        self.return_path = OTHER_PATH
        with self.assertRaisesRegex(SystemExit, "DFUに残っています"):
            self.restart()
        self.assertNotIn("/dev/ttyACM1", self.events)

    def test_version_failure_never_opens_usb(self):
        self.bad_executable = True
        with self.assertRaisesRegex(SystemExit, "dfu-utilを起動できません"):
            self.restart()
        self.assertEqual(self.events, ["version"])

    def test_ambiguous_cdc_never_opens_usb(self):
        self.add_cdc(OTHER_PATH, 1, "18")
        with self.assertRaisesRegex(SystemExit, "USB CDCが2台"):
            self.restart()
        self.assertEqual(self.events, ["version"])

    def test_energized_board_is_never_rebooted(self):
        self.motor_en = 1
        with self.assertRaisesRegex(SystemExit, "motor_en=0を確認できません"):
            self.restart()
        self.assertNotIn("reboot", self.events)

    def test_boolean_is_not_integer_motor_permission(self):
        self.motor_en = False
        with self.assertRaisesRegex(SystemExit, "motor_en=0を確認できません"):
            self.restart()
        self.assertNotIn("reboot", self.events)

    def test_return_must_also_be_stopped(self):
        self.motor_en_after_reboot = 1
        with self.assertRaisesRegex(SystemExit, "motor_en=0を確認できません"):
            self.restart()
        self.assertIn("/dev/ttyACM1", self.events)

    def test_short_reboot_write_never_calls_dfu_leave(self):
        self.short_write = True
        with self.assertRaisesRegex(SystemExit, "再起動コマンドを送信しきれません"):
            self.restart()
        self.assertNotIn("leave", self.events)


class FakeSerial:
    def __init__(self, test, motor_en):
        self.test = test
        self.motor_en = motor_en

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def reset_input_buffer(self):
        pass

    def readline(self, _):
        return json.dumps(dict(monitor=2, port="idle", motor_en=self.motor_en)).encode()

    def write(self, command):
        self.test.assertEqual(command, b"reboot-dfu\n")
        if self.test.short_write:
            return len(command) - 1
        self.test.events.append("reboot")
        (self.test.ttys / "ttyACM0" / "device").unlink()
        device = self.test.set_usb(self.test.dfu_path, restart.DFU_USB_ID, "5")
        if not self.test.delayed_serial:
            (device / "serial").write_text(self.test.dfu_serial)
        return len(command)

    def flush(self):
        self.test.assertFalse(self.test.short_write)


if __name__ == "__main__":
    unittest.main()
