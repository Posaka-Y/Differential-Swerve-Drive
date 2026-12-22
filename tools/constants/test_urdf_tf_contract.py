"""V3 contract regression tests. All synthetic changes stay in memory."""

import json
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET

from tools.constants import check_urdf_tf_contract as contract


class UrdfContractTest(unittest.TestCase):
    def setUp(self):
        self.robot = ET.parse(contract.URDF).getroot()

    def joint(self, name):
        return self.robot.find(f"joint[@name='{name}']")

    def align_limits(self):
        for name, lower, upper in (
            ("z_link", "-0.156", "0.200"),
            ("r_link", "-0.065", "0.305"),
            ("link", "-6.258751", "-1.595231"),
        ):
            self.joint(name).find("limit").attrib.update(lower=lower, upper=upper)

    def test_bridge_joint_order(self):
        from ros2_ws.src.dsd_ros2.dsd_ros2.central_bridge_node import JOINTS

        self.assertEqual(contract.JOINTS, JOINTS)

    def test_repository_export(self):
        report = contract.check(self.robot)
        self.assertEqual(report["roots"], ["base_link"])
        self.assertEqual(report["camera_chain"], [
            "base_link", "139", "z_frame_3", "aluminium_plate_2_1", "r_link_3",
        ])
        # Fusion nominal limits currently differ from the operating limits.
        self.assertEqual([e.split(":")[0] for e in report["errors"]],
                         ["z_link (m)", "r_link (m)", "link (rad)"])

    def test_json_fails_on_repository_mismatch(self):
        result = subprocess.run(
            [sys.executable, "-m", contract.__name__, "--json"],
            cwd=contract.ROOT, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertFalse(report["ok"])
        self.assertEqual(report["errors"], contract.check(self.robot)["errors"])

    def test_matching_with_export_rounding(self):
        self.align_limits()
        self.assertEqual(contract.check(self.robot)["errors"], [])

    def test_missing_joint(self):
        self.align_limits()
        self.robot.remove(self.joint("wheel_link_2"))
        self.assertIn("missing bridge joint: wheel_link_2", contract.check(self.robot)["errors"])

    def test_wrong_limit(self):
        self.align_limits()
        self.joint("z_link").find("limit").set("upper", "0.201")
        self.assertEqual(contract.check(self.robot)["errors"],
                         ["z_link (m): URDF [-0.156, 0.201], expected [-0.156, 0.2]"])

    def test_missing_camera_parent(self):
        self.align_limits()
        self.robot.remove(self.robot.find("link[@name='r_link_3']"))
        self.assertIn("camera parent r_link_3", str(contract.check(self.robot)["errors"]))

    def test_camera_bypasses_upper_axes(self):
        self.align_limits()
        self.joint("r_link").find("parent").set("link", "base_link")
        self.assertIn("camera parent r_link_3", str(contract.check(self.robot)["errors"]))

    def test_wrong_root(self):
        self.align_limits()
        self.robot.find("link[@name='base_link']").set("name", "wrong")
        for parent in self.robot.findall("joint/parent[@link='base_link']"):
            parent.set("link", "wrong")
        self.assertIn("expected root base_link", str(contract.check(self.robot)["errors"]))


if __name__ == "__main__":
    unittest.main()
