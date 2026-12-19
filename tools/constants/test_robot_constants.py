import json
import re
import subprocess
import sys
import unittest

from tools.constants import gen_robot_constants as gen
from tools.constants import robot_constants as rc
from tools.linux import path_planner as planner


class ConstantsTest(unittest.TestCase):
    def test_generated(self):
        subprocess.run([sys.executable, gen.__file__, "--check"], check=True)
        config = json.loads(gen.SOURCE.read_text())
        self.assertEqual(rc.CONSTANTS_HASH, int(gen.compatible_profile(config), 16))
        for name, value in config.items():
            self.assertEqual(getattr(rc, name.upper()), value)

    def test_control_compatibility(self):
        config = json.loads(gen.SOURCE.read_text())
        profile = gen.compatible_profile(config)
        self.assertEqual(profile, "cc9ba9fa")
        config["upper_body"]["j601"]["open_us"] += 50
        config["odometry"]["lidar_link"]["xyz_m"][0] += 0.01
        config["drive"]["flip_hysteresis_deg"] += 1
        self.assertEqual(gen.compatible_profile(config), profile)
        config["drive"]["wheel_radius_m"] += 0.001
        self.assertNotEqual(gen.compatible_profile(config), profile)

    def test_invariants(self):
        for key in ("wheel_radius_m", "module_radius_m", "drive_ratio", "steer_ratio"):
            config = json.loads(gen.SOURCE.read_text())
            config["drive"][key] = 0
            with self.assertRaises(ValueError):
                gen.validate(config)
        for group, key, bad in (("upper_body", "homing_order", ["R_min", "Z_min", "Z_max"]),
                                ("odometry", "counts_per_rev", 0),
                                ("drive", "unit1_phase_deg", -150)):
            config = json.loads(gen.SOURCE.read_text())
            config[group][key] = bad
            with self.assertRaises(ValueError):
                gen.validate(config)
        self.assertAlmostEqual(rc.DRIVE["drive_ratio"], 32 / 11)
        self.assertAlmostEqual(rc.DRIVE["steer_ratio"], 8 / 11)
        self.assertAlmostEqual(rc.DRIVE["planned_motor_rpm"], 469 * 0.90)
        (a, b, c), (d, e, f), (g, h, i) = rc.ODOMETRY["imu_link"]["rotation_to_base"]
        self.assertEqual(a*(e*i-f*h) - b*(d*i-f*g) + c*(d*h-e*g), 1)
        self.assertEqual(rc.UPPER_BODY["homing_order"], ["Z_max", "R_min", "Z_min"])
        self.assertEqual(rc.SAFETY_LIMITS, dict(teleop_timeout_ms=150, commit_lease_ms=50,
                                                chunk_horizon_ms=[50, 150]))

    def test_geometry(self):
        header = (gen.ROOT / "central_firmware/include/control/swerve_coordinator.h").read_text()
        for field, macro, value in [
            ("WheelRadiusM", "wheel_radius_m", planner.WHEEL_RADIUS_M),
            ("ModuleRadiusM", "module_radius_m", planner.MODULE_RADIUS_M),
            ("Unit1PhaseDeg", "unit1_phase_deg", planner.MODULE_UNIT1_PHASE_DEG),
        ]:
            self.assertIn(f"kProject{field} = DSD_DRIVE_{macro.upper()};", header)
            self.assertEqual(rc.DRIVE[macro], value)
        for module, (x, y) in zip(rc.DRIVE["modules"], planner.MODULE_POSITIONS_M):
            self.assertAlmostEqual(module["x_m"], x)
            self.assertAlmostEqual(module["y_m"], y)

    def test_odometry(self):
        source = (gen.ROOT / "firmware/src/odometry.c").read_text()
        o = rc.ODOMETRY
        diameter, counts = re.search(r"mm_count=([\d.]+)f\*PI/([\d.]+)f", source).groups()
        self.assertEqual(float(diameter), 1000 * o["wheel_diameter_m"])
        self.assertEqual(float(counts), o["counts_per_rev"])
        self.assertIn(f'transverse-{1000*o["j4"]["x_m"]}f*a', source)
        self.assertIn(f'(right-left)/{1000*(o["j6"]["y_m"]-o["j5"]["y_m"])}f', source)
        # Longitudinal encoders do not use their forward offset in odometry.c.
        for index, name in enumerate(("transverse", "right", "left")):
            wheel = o[f"j{index+4}"]
            sign = "-" if wheel["count_sign"] == -1 else ""
            self.assertIn(f"{name}={sign}d[{index}]*mm_count", source)
        self.assertEqual(o["j5"]["x_m"], o["j6"]["x_m"])
        self.assertEqual(o["j6"]["x_m"], 0.193)

    def test_upper(self):
        cad = json.loads((gen.ROOT / "simulation/isaac_sim/upper_limits_2026-11-28.json").read_text())
        limits = rc.UPPER_BODY["urdf_limits"]
        for axis in ("z", "r"):
            self.assertEqual(limits[axis+"_m"], cad["sim_limits_m"][axis])
        for i, switch in enumerate(("J501", "J502")):
            contact = cad["contact_estimates"][switch]["cad_contact_deg_approx"]
            self.assertAlmostEqual(limits["theta_deg"][i], contact + (1-2*i)*cad["theta_soft_margin_deg"])
