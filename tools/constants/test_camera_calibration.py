import copy
import math
import unittest

from simulation.isaac_sim.perception import ak_camera
from tools.constants import camera_calibration as cc


class CameraCalibrationTest(unittest.TestCase):
    def test_matches_ak_camera_z_sweep(self):
        cfg = cc.load()
        intr = cfg["intrinsics_native"]
        self.assertAlmostEqual(intr["fx"], ak_camera.Z_CALIB_FOCAL, places=6)
        self.assertAlmostEqual(intr["cx"], float(ak_camera.Z_CALIB_CENTER[0]), places=6)
        self.assertAlmostEqual(intr["cy"], float(ak_camera.Z_CALIB_CENTER[1]), places=6)
        self.assertAlmostEqual(intr["k1"], ak_camera.Z_CALIB_K1, places=6)
        self.assertAlmostEqual(intr["k2"], ak_camera.Z_CALIB_K2, places=6)
        zs = cfg["extrinsics"]["z_sweep_2026_12_16"]
        self.assertAlmostEqual(zs["h0_m"] * 1000.0, ak_camera.H0_MM, places=4)
        self.assertAlmostEqual(zs["h_top_m"] * 1000.0, ak_camera.H_TOP_MM, places=4)
        self.assertAlmostEqual(math.radians(zs["tilt_rx_deg"]), ak_camera.TILT_RX_RAD, places=6)
        self.assertAlmostEqual(math.radians(zs["tilt_ry_deg"]), ak_camera.TILT_RY_RAD, places=6)
        self.assertAlmostEqual(cc.camera_height_m(cfg, 0.25) * 1000.0, ak_camera.camera_height_mm(250.0), places=6)

    def test_scaled_camera_info_modes(self):
        cfg = cc.load()
        track = cc.scaled_camera_info_dict(cfg, "track")
        calib = cc.scaled_camera_info_dict(cfg, "calib")
        self.assertEqual((track["width"], track["height"]), (1344, 760))
        self.assertEqual((calib["width"], calib["height"]), (2688, 1520))
        self.assertAlmostEqual(track["k"][0] * 2.0, calib["k"][0], places=6)
        self.assertEqual(track["frame_id"], "camera_optical_frame")
        self.assertEqual(len(track["d"]), 5)
        self.assertEqual(len(track["k"]), 9)
        self.assertEqual(len(track["p"]), 12)

    def test_invariants(self):
        base = cc.load()
        bad_rot = copy.deepcopy(base)
        bad_rot["extrinsics"]["mount_to_parent_cad"]["rotation_to_parent"][0][2] = 1.0
        with self.assertRaises(ValueError):
            cc.validate(bad_rot)

        bad_delay = copy.deepcopy(base)
        bad_delay["timing"]["exposure_delay_ms"] = -1.0
        with self.assertRaises(ValueError):
            cc.validate(bad_delay)


if __name__ == "__main__":
    unittest.main()
