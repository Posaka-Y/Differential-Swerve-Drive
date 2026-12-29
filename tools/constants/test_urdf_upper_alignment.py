"""CPU-only checks against the production Fusion, Isaac and calibration inputs."""
import itertools
import math
import sys
import unittest
from unittest.mock import patch

import numpy as np
from numpy.testing import assert_allclose

from tools.constants import urdf_upper_alignment as a


def fk(z, r, theta=-math.pi):
    q_z, q_r, q_theta, _ = a.upper_si_to_urdf_joints(z, r, theta, 1)
    return a.urdf_fk_r_link_3(a.URDF, q_theta, q_z, q_r)


class UpperAlignmentTest(unittest.TestCase):
    def test_switch_relative_round_trip(self):
        for si in itertools.product((0, .139, .3595), (0, .147, .373026),
                                    np.deg2rad([-358.6, -200, -91.4]), (1, 2)):
            q = a.upper_si_to_urdf_joints(*si)
            assert_allclose(a.upper_urdf_joints_to_si(*q), si, atol=1e-15, rtol=0)
            self.assertEqual(q[2], si[2])  # continuous, no wrap
            self.assertEqual(q[3], -.06 if si[3] == 2 else 0)
        assert_allclose(a.upper_si_to_urdf_joints(0, 0, -4, 1), [-.157242, .306336, -4, 0])
        assert_allclose(a.upper_si_to_urdf_joints(.3595, .373026, -4, 2), [.202258, -.066690, -4, -.06])
        with self.assertRaises(ValueError):
            a.upper_si_to_urdf_joints(0, 0, -4, 0)
        with self.assertRaises(ValueError):
            a.upper_urdf_joints_to_si(0, 0, -4, -.01)

    def test_v3_guard_coordinates_are_distinct(self):
        for si in itertools.product((-.156, .042, .2), (-.065, .145, .305), (-6., -2.), (1, 2)):
            q = a.firmware_si_to_urdf_joints(*si)
            assert_allclose(q[:3], [si[0], .24 - si[1], si[2]], atol=1e-15, rtol=0)
            assert_allclose(a.urdf_joints_to_firmware_si(*q), si, atol=1e-15, rtol=0)
        start = a.firmware_si_to_urdf_joints(-.156, -.065, -4, 1)
        assert_allclose(a.upper_urdf_joints_to_si(*start)[:2], [.001242, .001336])

    def test_fusion_vs_contacts_vs_guard(self):
        rows = a.diagnose()["limits"]
        # For each joint: XML endpoints, CAD first contacts, inward margins,
        # then guard minus XML. Different endpoint deltas disprove a rigid shift.
        expected = {
            "z_link": ([-.1675, .195], [-.157242, .201508], [.001242, .001508], [.0115, .005]),
            "r_link": ([.125, .505], [-.066690, .306336], [.001690, .001336], [-.19, -.20]),
            "link": ([-270, 0], [-359.6, -90.4], [1, 1], [-88.6, -91.4]),
        }
        for name, values in expected.items():
            row = rows[name]
            for key, target in zip(("xml", "contact", "guard_inset", "guard_minus_xml"), values):
                assert_allclose(row[key], target, atol=2e-6 if name == "link" else 1e-12, rtol=0)
            assert_allclose(row["guard"], row["constants"], atol=1e-12, rtol=0)
        self.assertAlmostEqual(a.SWEEP["z_max_m"] - np.ptp(rows["z_link"]["contact"]), .000750)
        self.assertAlmostEqual(np.ptp(rows["r_link"]["contact"]), .373026)

    def test_isaac_world_uses_identical_origins_axes_and_positions(self):
        # UpperBody is the CPU reference for the local transforms authored to USD.
        # Validate the matching URDF/USD digests via the simulator's own loader.
        with patch.object(sys, "path", [str(a.SIM), *sys.path]):
            import upper_motion as sim
        profile = sim.load_limit_profile(a.PROFILE, a.URDF, sim.DEFAULT_ASSET)
        body = sim.UpperBody(a.URDF, {"limit_profile": profile})
        assert_allclose(body.limits, [np.deg2rad([-358.6, -91.4]), [-.156, .2], [-.065, .305]])
        for q in [(0, 0, 0), *itertools.product(*body.limits), (-3.12, .03, .143)]:
            assert_allclose(a.urdf_fk_r_link_3(a.URDF, *q), body.world(q)["r_link_3"],
                            atol=2e-15, rtol=0)

    def test_z_travel_and_camera_registration(self):
        report = a.diagnose()["camera"]
        assert_allclose(report["cad_floor_heights_m"], [.165650, .525150], atol=2e-7, rtol=0)
        assert_allclose(report["sweep_minus_cad_m"], [-.00714, -.00714], atol=2e-7, rtol=0)
        base_z = report["sim_base_height_m"]
        mount = a.registered_camera_mount(base_z)
        for theta, r in itertools.product((-6., -math.pi, -1.6), (0, .373026)):
            low, high = (fk(z, r, theta) for z in (0, .3595))
            # Fusion exports RPY to 6 decimals. Do not snap the FK axes.
            assert_allclose(high[:3, 3] - low[:3, 3], [0, 0, .3595], atol=5e-7, rtol=0)
            heights = [(p @ mount)[2, 3] + base_z for p in (low, high)]
            assert_allclose(heights, [.15851, .51801], atol=1e-6, rtol=0)
            self.assertAlmostEqual(heights[1] - heights[0], .3595, places=12)

    def test_camera_conventions(self):
        with patch.object(sys, "path", [str(a.SIM), *sys.path]):
            from upper_camera import CAMERA_TO_LINK_USD
            from perception import ak_camera
        usd = np.array(CAMERA_TO_LINK_USD).reshape(4, 4).T
        mount = a.camera_mount()
        assert_allclose(mount[:3, 3], usd[:3, 3])
        optical = mount[:3, :3] @ a.OPTICAL_TO_CAMERA
        assert_allclose(optical, usd[:3, :3] @ np.diag([1, -1, -1]))
        assert_allclose(fk(0, 0)[:3, :3] @ optical[:, 2], [0, 0, -1], atol=1e-6)
        fitted = a.registered_camera_mount(.0338)[:3, :3] @ a.OPTICAL_TO_CAMERA
        assert_allclose(fitted, optical @ ak_camera.R_CAM_FROM_RAIL.T, atol=1e-12)

    def test_radial_slide_and_extension_are_opposite(self):
        # At -180 deg the link origin is on +X and the gripper is on -X.
        # Its 645 mm local offset crosses the pivot. Compare translation along
        # the rail, not the norm of XY (there is a 1.5 mm lateral offset).
        for stroke in (.370, .373026, .380):
            start = a.urdf_fk_r_link_3(a.URDF, -math.pi, 0, .125)
            end = a.urdf_fk_r_link_3(a.URDF, -math.pi, 0, .125 + stroke)
            delta = end[:3, 3] - start[:3, 3]
            assert_allclose(delta, [stroke, 0, 0], atol=3e-7, rtol=0)
            self.assertAlmostEqual(np.linalg.norm(delta), stroke, places=14)
            self.assertGreater(np.linalg.norm(end[:2, 3]), np.linalg.norm(start[:2, 3]))
        r = a.diagnose()["r_at_minus_180_deg"]
        assert_allclose(r["link_x_m"], [.487060, .114034], atol=3e-7, rtol=0)
        assert_allclose(r["gripper_x_m"], [-.157940, -.530966], atol=3e-7, rtol=0)
        start, end = fk(0, 0), fk(0, .373026)
        for mount in (np.eye(4), a.camera_mount()):
            delta = (end @ mount - start @ mount)[:3, 3]
            self.assertAlmostEqual(np.linalg.norm(delta), .373026, places=14)
            self.assertLess(delta[0], 0)

    def test_positive_theta_is_ccw_about_base_z(self):
        start, end = fk(.1, .12, -math.pi), fk(.1, .12, -math.pi / 2)
        ccw = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
        assert_allclose(end[:3, :3], ccw @ start[:3, :3], atol=2e-6, rtol=0)
        assert_allclose(end[:3, 3], ccw @ start[:3, 3], atol=3e-6, rtol=0)


if __name__ == "__main__":
    unittest.main()
