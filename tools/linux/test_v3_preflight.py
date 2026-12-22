"""No real ports, input devices or ROS installation required."""

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tools.linux import v3_preflight as pf


class PreflightTest(unittest.TestCase):
    def test_constants_generated_missing_mismatch(self):
        header = pf.HEADER.read_text()
        self.assertEqual(pf.constants()[0], "PASS")
        original = Path.read_text
        for content in ("", header.replace("UINT32_C(0x", "UINT32_C(0x0"),
                        "#define DSD_ROBOT_CONSTANTS_HASH UINT32_C(0x00000000)"):
            with self.subTest(content=content[:30]), patch.object(
                Path, "read_text", lambda path: content if path == pf.HEADER else original(path)
            ), patch.object(pf, "workspace", return_value=("PASS", "")):
                self.assertEqual(pf.diagnose("sim")[0]["status"], "FAIL")

    def test_camera_and_contract_fail_independently(self):
        self.assertEqual(pf.camera()[0], "PASS")
        with patch.object(pf.camera_calibration, "load", side_effect=ValueError("invalid delay")), \
                patch.object(pf.ET, "parse", side_effect=pf.ET.ParseError("invalid XML")), \
                patch.object(pf, "workspace", return_value=("PASS", "")):
            rows = pf.diagnose("sim")
        self.assertIn("invalid delay", rows[1]["detail"])
        self.assertIn("invalid XML", rows[2]["detail"])
        self.assertEqual([r["status"] for r in rows[1:3]], ["FAIL", "FAIL"])
        self.assertEqual(rows[-1]["status"], "PASS")

    def test_repository_urdf(self):
        status, detail = pf.urdf()
        self.assertIn(status, ("PASS", "WARN"), detail)

    def test_urdf_known_only(self):
        known = sorted(pf.KNOWN_LIMITS)
        for errors, expected in [
            ([], "PASS"), (known, "WARN"), (known + ["missing joint"], "FAIL"),
            ([known[0].replace("0.0", "0.1")], "FAIL"),
        ]:
            with self.subTest(errors=errors), patch.object(pf.contract, "check", return_value={"errors": errors}):
                status, detail = pf.urdf()
                self.assertEqual(status, expected)
                for error in errors:
                    self.assertIn(error, detail)

    def test_device_selection(self):
        e = SimpleNamespace(EV_ABS=1, EV_KEY=2, ABS_X=3, ABS_Y=4, ABS_RX=5, ABS_RY=6,
                            BTN_START=7, BTN_EAST=8, BTN_TR=9, BTN_TL=10, BTN_WEST=11)
        evdev = Mock(ecodes=e)
        other, unplugged, touch, pad = [Mock() for _ in range(4)]
        for device in (unplugged, touch, pad):
            device.info = SimpleNamespace(vendor=0x054C, product=0x0CE6)
        unplugged.capabilities.side_effect = OSError()
        unplugged.close.side_effect = OSError()
        touch.capabilities.return_value = {1: [3, 4]}
        pad.capabilities.return_value = {1: [3, 4, 5, 6], 2: [7, 8, 9, 10, 11]}
        pad.path = "event4"
        evdev.list_devices.return_value = list(range(5))
        evdev.InputDevice.side_effect = [PermissionError(), other, unplugged, touch, pad]
        with patch.dict(sys.modules, evdev=evdev):
            self.assertEqual(pf.dualsense(), ("PASS", "event4"))
            for device in (other, unplugged, touch, pad):
                device.close.assert_called_once()
            evdev.list_devices.return_value = []
            self.assertEqual(pf.dualsense()[0], "FAIL")

    @patch.object(pf.shutil, "which", return_value="/bin/ros2")
    @patch.object(pf.subprocess, "run")
    @patch.object(pf, "find_dualsense", return_value=None)
    @patch.object(pf.os, "access", side_effect=[True, False, True])
    @patch.object(pf.os.path, "exists", side_effect=[True, False, True, True])
    def test_hardware(self, exists, access, find, run, which):
        run.side_effect = [
            SimpleNamespace(returncode=0, stdout="/overlay"),
            SimpleNamespace(returncode=1, stderr="missing dsd_msgs"),
            pf.subprocess.TimeoutExpired("ros2", 10),
        ]
        rows = {r["name"]: r for r in pf.diagnose("hardware", ["/extra", "/extra"])}
        self.assertEqual([rows[p]["status"] for p in (*pf.PORTS, "/extra")], ["PASS", "FAIL", "FAIL", "PASS"])
        self.assertIn("missing", rows[pf.PORTS[1]]["detail"])
        self.assertIn("permission", rows[pf.PORTS[2]]["detail"])
        self.assertEqual(rows["DualSense"]["status"], "FAIL")
        self.assertEqual(rows["ros2"]["status"], "PASS")
        self.assertEqual(rows["urg_node2_nl"]["status"], "PASS")
        self.assertEqual(rows["dsd_msgs"]["status"], "FAIL")
        self.assertIn("TimeoutExpired", rows["rosbag2_storage_mcap"]["detail"])
        self.assertEqual(run.call_args.args[0], ["ros2", "pkg", "prefix", "rosbag2_storage_mcap"])
        self.assertNotIn("sil_bridge_cli", rows)

    def test_bench(self):
        with patch.object(pf, "port", return_value=("PASS", "")) as port, \
                patch.object(pf, "dualsense", return_value=("PASS", "")) as pad, \
                patch.object(pf.shutil, "which", return_value="ros2"), \
                patch.object(pf, "command", return_value=("PASS", "")) as command, redirect_stdout(io.StringIO()):
            self.assertEqual(pf.main(["--mode", "bench"]), 0)
            port.assert_called_once_with("/dev/dsd-central")
            pad.assert_called_once_with()
            self.assertEqual([call.args[0][-1] for call in command.call_args_list],
                             ["import dsd_msgs.msg", "import dsd_ros2.central_bridge_node", "import dsd_ros2.teleop_node"])
            command.return_value = ("FAIL", "missing module")
            self.assertEqual(pf.main(["--mode", "bench"]), 1)

    def test_central_only(self):
        with patch.object(pf, "port", return_value=("PASS", "")) as port, \
                patch.object(pf, "dualsense") as pad, patch.object(pf.shutil, "which", return_value="ros2"), \
                patch.object(pf, "command", return_value=("PASS", "")) as command, redirect_stdout(io.StringIO()):
            self.assertEqual(pf.main(["--mode", "central"]), 0)
            pad.assert_not_called()
            port.assert_called_once_with("/dev/dsd-central")
            command.assert_called_once_with(["ros2", "pkg", "prefix", "dsd_msgs"], None)
            port.return_value = ("FAIL", "missing")
            self.assertEqual(pf.main(["--mode", "central"]), 1)
            port.return_value = ("PASS", "")
            command.return_value = ("FAIL", "missing dsd_msgs")
            self.assertEqual(pf.main(["--mode", "central"]), 1)
            self.assertEqual([r["name"] for r in pf.diagnose("central", ["/extra"])],
                             ["CONSTANTS_HASH", "/dev/dsd-central", "/extra", "ros2", "dsd_msgs"])

    def test_missing_ros(self):
        with patch.object(pf.shutil, "which", return_value=None), \
                patch.object(pf, "find_dualsense", side_effect=ImportError("evdev")), \
                patch.object(pf, "port", return_value=("PASS", "")), \
                patch.object(pf.subprocess, "run", side_effect=FileNotFoundError("ros2")):
            rows = pf.diagnose("hardware")
        self.assertTrue(all(r["status"] == "FAIL" for r in rows[-5:]))

    @patch.object(pf.subprocess, "run")
    @patch.object(pf.importlib.util, "find_spec")
    @patch.object(pf.os, "access")
    @patch.object(Path, "is_file")
    def test_sim(self, is_file, access, find_spec, run):
        run.return_value = SimpleNamespace(returncode=0)
        is_file.return_value = access.return_value = True
        rows = pf.diagnose("sim")
        self.assertEqual([r["status"] for r in rows[-2:]], ["PASS", "PASS"])
        self.assertEqual(run.call_args.args[0][0], sys.executable)
        find_spec.return_value = None
        run.return_value = SimpleNamespace(returncode=1, stdout="import failed", stderr="")
        for is_present in (True, False):
            is_file.return_value, access.return_value = is_present, False
            rows = pf.diagnose("sim")
            self.assertEqual([r["status"] for r in rows[-2:]], ["FAIL", "FAIL"])
            self.assertIn("simulation/isaac_sim/run_ros2.sh", run.call_args.args[0])
            self.assertIn("import failed", rows[-1]["detail"])

    def test_cli(self):
        rows = [dict(name="urdf_tf", status="WARN", detail="known limits")]
        with patch.object(pf, "diagnose", return_value=rows) as probe, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(pf.main([]), 0)
            self.assertIn("WARN", out.getvalue())
            probe.assert_called_with("sim", [])
        rows.append(dict(name="DualSense", status="FAIL", detail="missing"))
        with patch.object(pf, "diagnose", return_value=rows) as probe, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(pf.main(["--mode", "hardware", "--port", "/extra", "--json"]), 1)
            probe.assert_called_with("hardware", ["/extra"])
            self.assertEqual(json.loads(out.getvalue()), dict(mode="hardware", ok=False, checks=rows))


if __name__ == "__main__":
    unittest.main()
