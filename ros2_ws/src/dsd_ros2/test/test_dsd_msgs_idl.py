"""Validate all dsd_msgs/*.msg files with ROS 2 rosidl_adapter.parser."""

import re
import unittest
from pathlib import Path
from xml.etree import ElementTree

from rosidl_adapter.parser import parse_message_file

MSG_DIR = Path(__file__).resolve().parents[2] / "dsd_msgs/msg"
CMAKE_PATH = MSG_DIR.parent / "CMakeLists.txt"
PKG_XML_PATH = MSG_DIR.parent / "package.xml"

EXPECTED_MESSAGES = {
    "CentralState",
    "DriveState",
    "UpperState",
    "PowerState",
    "ModeRequest",
    "TeleopInput",
    "TrajectorySegment",
    "TrajectoryChunk",
    "UpperGoal",
    "LocalizationStatus",
    "PlannerStatus",
    "DetectedObject",
    "DetectedObjectArray",
    "TrackedTarget",
    "TrackedTargetArray",
}


class DsdMsgsIdlTest(unittest.TestCase):
    def test_all_messages_parse_with_rosidl(self):
        msg_files = sorted(MSG_DIR.glob("*.msg"))
        names = {p.stem for p in msg_files}
        self.assertEqual(names, EXPECTED_MESSAGES)

        cmake_text = CMAKE_PATH.read_text()
        cmake_msgs = set(re.findall(r'"msg/([^"]+)\.msg"', cmake_text))
        self.assertEqual(cmake_msgs, EXPECTED_MESSAGES)

        for path in msg_files:
            spec = parse_message_file("dsd_msgs", path)
            self.assertEqual(spec.msg_name, path.stem)
            self.assertGreater(len(spec.fields), 0)

    def test_header_and_package_manifest(self):
        stamped = EXPECTED_MESSAGES - {"TrajectorySegment", "DetectedObject", "TrackedTarget"}
        for name in stamped:
            spec = parse_message_file("dsd_msgs", MSG_DIR / f"{name}.msg")
            self.assertEqual(spec.fields[0].name, "header", f"{name} must start with std_msgs/Header")
            self.assertEqual(spec.fields[0].type.pkg_name, "std_msgs")
            self.assertEqual(spec.fields[0].type.type, "Header")

        root = ElementTree.fromstring(PKG_XML_PATH.read_text())
        self.assertEqual(root.findtext("name"), "dsd_msgs")
        groups = [el.text for el in root.findall("member_of_group")]
        self.assertIn("rosidl_interface_packages", groups)


if __name__ == "__main__":
    unittest.main()
