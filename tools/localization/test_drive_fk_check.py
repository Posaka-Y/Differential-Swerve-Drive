"""Synthetic rigid motion for the drive FK check. No private logs or hardware."""
import unittest

import numpy as np

from tools.localization import drive_fk_check as fk


def drive_rows(v, omega, phase_deg, t):
    """DRIVE_STATE-like rows for a rigid twist on a 0.25 m ring at a given phase."""
    rows = []
    for j in range(3):
        p = .25 * np.exp(1j * np.radians(phase_deg + 120 * j))
        w = v + 1j * omega * p
        steer = np.degrees(np.angle(w)) - fk.STEER_OFFSET_DEG[j]
        rpm = abs(w) / (2 * np.pi / 60 * fk.WHEEL_RADIUS_M)
        rows.append(np.column_stack((t, np.full_like(t, steer), np.full_like(t, rpm))))
    return rows


class DriveFk(unittest.TestCase):
    def test_translation_is_independent_of_ring_phase(self):
        t = np.arange(0, 1, .02)
        for phase in (0, 37, 150):
            grid, v = fk.body_velocity(drive_rows(.3 - .2j, .8, phase, t))
            np.testing.assert_allclose(v, .3 - .2j, atol=1e-9)

    def test_complex_gain_recovers_scale_and_angle(self):
        g = 1.02 * np.exp(1j * np.radians(.5))
        legs = []
        for ref in (1000j, -1000j, -800, 800):
            raw = ref / g
            legs.append({"fk_raw": np.array([raw.real, raw.imag]), "lidar": np.array([ref.real, ref.imag])})
        self.assertAlmostEqual(fk.complex_gain(legs), g)


if __name__ == "__main__":
    unittest.main()
