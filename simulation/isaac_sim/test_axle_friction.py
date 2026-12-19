import unittest

from .axle_friction import AxleFriction, coefficients, float_prior, raw_to_joint_nm


class AxleTest(unittest.TestCase):
    def test_units(self):
        # One joint turn per second: 60 / R mode rpm, paired motor currents.
        prior = float_prior()
        for mode, ratio, static, kinetic, viscosity in (
            (
                "drive",
                160 / 55,
                391.85812686,
                (171.20400497 + 160.57370069) / 2,
                0.34506142182,
            ),
            ("steer", 40 / 55, 372.79544616, 372.79544616, 0.17372861913),
        ):
            fs, fc, b = coefficients(prior, mode, 1)
            gain = 2 * (20 / 16384) * 0.3 * 0.8 / ratio
            self.assertAlmostEqual(
                raw_to_joint_nm(mode, -16384), -2 * 20 * 0.3 * 0.8 / ratio
            )
            self.assertAlmostEqual(fs, static * gain)
            self.assertAlmostEqual(fc, kinetic * gain)
            self.assertAlmostEqual(b * 6.28318530718, gain * viscosity * 60 / ratio)
        fs, fc, _ = coefficients(prior, "drive", 3)
        self.assertEqual(fs, fc)

    def test_candidates(self):
        p = {
            "parameters": {
                "drive_static_nm": {"value": 0.1},
                "drive_static_nm2": {"value": 0.05},
            }
        }
        self.assertEqual(coefficients(p, "drive", 1), (0.1, 0, 0))
        self.assertEqual(coefficients(p, "drive", 2), (0.05, 0, 0))
        self.assertEqual(coefficients({}, "drive", 3), (0, 0, 0))
        efforts = object()
        self.assertIs(AxleFriction(1, 0.001, [p]).apply(efforts, None), efforts)
        for bad in (
            {"drag_nm": 0.01},
            {"drive_static_nm": 0.02, "drive_kinetic_nm": 0.03},
            {"drive_viscous": float("nan")},
            {"stribeck_rad_s": 1},
        ):
            with self.assertRaises(ValueError):
                coefficients({"drive_static_nm": 0.1, **bad}, "drive", 1)
