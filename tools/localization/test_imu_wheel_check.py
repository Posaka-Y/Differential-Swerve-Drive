"""Synthetic timestamps, rigid motions and faults. No private logs or hardware."""
from dataclasses import replace
import math
import unittest

import numpy as np

from tools.localization import imu_wheel_check as check
from tools.localization.odom_spring_review import fit_first_two, replay_basis, wheel_travel


def stream(t, values, latency=.005):
    return check.Stream(t, t + latency, np.arange(len(t)), np.asarray(values))


def motion(vx=0., vy=0., omega=0., acceleration=0., freeze=None):
    """IMU means are centred on intervals, counts are at boundaries."""
    t = np.arange(101) * .02
    mid = t[:-1] + .01
    y_speed = vy + acceleration * mid
    j4 = -(y_speed + .200 * omega)
    j5 = np.full_like(mid, -(vx + .080 * omega))
    j6 = np.full_like(mid, vx - .080 * omega)
    if freeze is not None:
        j4[freeze:] = 0
    d = np.column_stack((j4, j5, j6)) * 20 / check.MM_PER_COUNT
    counts = np.rint(np.vstack((np.zeros(3), np.cumsum(d, axis=0)))).astype(np.int64)
    imu = np.zeros((len(mid), 6))
    imu[:, 2] = -np.degrees(omega)
    imu[:, 3] = acceleration + vx * omega
    imu[:, 4] = -omega * (y_speed + .236 * omega)
    return stream(mid, imu, .024), stream(t, counts)


class Diagnostics(unittest.TestCase):
    def test_measured_acceleration_is_not_wheel_loss(self):
        imu, counts = motion(vy=-.5, acceleration=2.)
        c = check.align(imu, counts, np.zeros(6))
        ready, wheel, inertial = check.velocity_changes(c)
        self.assertTrue(np.all(ready >= counts.receipt[7:]))
        self.assertTrue(np.all(ready >= imu.receipt[6:]))
        np.testing.assert_allclose(wheel[:, 1], .2, atol=.0012)
        np.testing.assert_allclose(wheel, inertial, atol=.0012)

    def test_offset_and_cross_product_during_turn(self):
        imu, counts = motion(.4, -.3, 1.)
        c = check.align(imu, counts, np.zeros(6))
        np.testing.assert_allclose(c.velocity[:, 1], -.3 + .236, atol=.0012)
        np.testing.assert_allclose(c.accel, 0, atol=.0012)
        _, err = check.pair_disagreement(c, counts)
        np.testing.assert_allclose(err, 0, atol=.05)
        broken = counts.values.copy()
        broken[45:, 1] = broken[44, 1]
        bad = replace(counts, values=broken)
        _, mismatch = check.pair_disagreement(check.align(imu, bad, np.zeros(6)), bad)
        self.assertGreater(np.nanmax(check.sustained(mismatch)), 90.)

    def test_real_deceleration_and_freeze_have_different_signatures(self):
        imu, counts = motion(vy=-.5, freeze=50)
        c = check.align(imu, counts, np.zeros(6))
        ready, wheel, inertial = check.velocity_changes(c)
        first, = np.flatnonzero(check.sustained(wheel[:, 1] - inertial[:, 1]) > .16)[:1]
        self.assertGreaterEqual(ready[first], 1.04)
        self.assertLess(ready[first], 1.10)
        self.assertAlmostEqual(np.nanmax(wheel[:, 1]), .5, delta=.002)
        # A later record must never change an already available result.
        for deadline in (1.02, 1.055, 1.12, 1.33):
            def prefix(s):
                i = s.receipt <= deadline
                return check.Stream(s.capture[i], s.receipt[i], s.seq[i], s.values[i])
            short = check.align(prefix(imu), prefix(counts), np.zeros(6))
            tr, wr, ar = check.velocity_changes(short)
            full = (ready <= deadline) & np.isfinite(wheel[:, 1])
            ok = np.isfinite(wr[:, 1])
            np.testing.assert_allclose(tr[ok], ready[full])
            np.testing.assert_allclose(wr[ok] - ar[ok], (wheel - inertial)[full])

    def test_gaps_reset_persistence_and_invalid_reference_is_rejected(self):
        imu, counts = motion(vy=.5, freeze=50)
        imu.seq[50:] += 1
        c = check.align(imu, counts, np.zeros(6))
        _, wheel, inertial = check.velocity_changes(c)
        self.assertTrue(np.isnan(wheel).any())
        self.assertLess(np.nanmax(check.sustained(wheel[:, 1] - inertial[:, 1])), .16)
        x = np.array([.2, -.3, np.nan, -.3, -.2, .1])
        np.testing.assert_allclose(check.sustained(x), [0., 0., np.nan, 0., .2, 0.])
        t = np.arange(200) * .01
        pose = stream(t, np.zeros((200, 3)))
        with self.assertRaisesRegex(ValueError, "reference"):
            check.rest_reference(pose, imu, 1.8)
        imu.seq[50:] -= 1
        pose.values[100, 2] = .2
        with self.assertRaisesRegex(ValueError, "reference"):
            check.rest_reference(pose, imu, 1.8)

    def test_extrapolation_uses_only_pre_fault_wheels(self):
        imu, counts = motion(vy=-.5, freeze=50)
        c = check.align(imu, counts, np.zeros(6))
        pose = stream(np.arange(201) * .01, np.zeros((201, 3)))
        for corrupted in (False, True):
            if corrupted:
                c.velocity[46:] = 999
            y = check.predict_y(c, imu, np.zeros(6), pose, 0, 45, 1., 1.3)
            np.testing.assert_allclose(y, [-150, -150], atol=.2)
        imu.seq[55:] += 1
        with self.assertRaisesRegex(ValueError, "gap"):
            check.predict_y(c, imu, np.zeros(6), pose, 0, 45, 1., 1.3)

    def test_wheel_projection_signs_and_closure(self):
        spin = np.array([[0., 0., 0.], [0., 0., 1.]])
        np.testing.assert_allclose(wheel_travel(spin), [200, 80, -80])
        left = np.array([[0., 0., math.pi / 2], [-1., 0., math.pi / 2]])
        np.testing.assert_allclose(wheel_travel(left), [1000, 0, 0], atol=1e-10)
        counts = np.array([[0, 0, 0], [-100, -200, 200], [0, 0, 0]])
        np.testing.assert_allclose(replay_basis(counts[:2], np.zeros(2)),
                                   np.array([[0, 100], [100, 0], [100, 0]]) * check.MM_PER_COUNT, atol=1e-12)
        np.testing.assert_allclose(replay_basis(counts, np.zeros(3)), 0., atol=1e-12)
        with self.assertRaises(ValueError):
            wheel_travel(np.array([[0., 0., 0.], [np.nan, 1., 0.]]))

    def test_disjoint_calibration(self):
        legs = [dict(radius_mm=[28.]), dict(radius_mm=[30.]),
                dict(radius_mm=[28., 29.]), dict(radius_mm=[29., 30.])]
        a = dict(run="a1", stops=dict(legs=legs))
        with self.assertRaises(ValueError):
            fit_first_two([a, a])
        np.testing.assert_allclose(fit_first_two([a, dict(a, run="a2")]) * 29., [29., 28.5, 29.5])


if __name__ == "__main__":
    unittest.main()
