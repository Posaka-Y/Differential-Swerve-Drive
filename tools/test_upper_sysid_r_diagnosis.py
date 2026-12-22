"""Synthetic checks need NumPy, SciPy and gcc only. No hardware access."""
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

import numpy as np

from tools import upper_sysid_r_diagnosis as diag


TRUTH = diag.Model(9., 3.5, .2, 9., 6., .008, 1.012)


def segment(name, kind, t, pos, vel, cmd, target):
    zeros = np.zeros_like(t)
    return diag.sysid.TraceSegment(
        name=name, axis="r", kind=kind, payload="empty", posture_z_mm=330.,
        posture_r_mm=pos[0], stroke_mm=380., t=t, pos_mm=pos, vel_mm_s=vel,
        aux_vel_si=vel / diag.RPM_UNIT, cmd_out=cmd, meas_effort_si=zeros,
        target=target, v_ref_mm_s=zeros, integral=zeros, ref_pos_mm=pos.copy(),
        v_bus_v=zeros + 24., mode=zeros + 4, lim=zeros,
        params=diag.sysid._r_params_from_mcu_dict({}))


def synthetic_train():
    # Prescribe smooth velocities, analytically differentiate and invert the
    # discrete lag. This does not call the forward simulator under test.
    t = np.arange(2000) * .001
    for direction in (1, -1):
        w = 2 * np.pi * 3.
        v = direction * (100. + 55. * np.sin(w * t) + 20. * np.cos(2 * w * t))
        a = direction * w * (55. * np.cos(w * t) - 40. * np.sin(2 * w * t))
        q = 180. - 100. * direction + np.cumsum(v) * TRUTH.travel_per_rpm_distance * .001
        drag = TRUTH.extend_drag_n_s_m if direction > 0 else TRUTH.retract_drag_n_s_m
        f = TRUTH.effective_mass_kg * .001 * a + direction * TRUTH.coulomb_n + TRUTH.bias_n + drag * .001 * v
        cmd = (f + TRUTH.tau_s / .001 * np.diff(f, prepend=f[0])) * 1000. / diag.N_PER_A
        yield segment(f"{direction}_empty_motion", "accel_sweep", t, q, v, cmd, q)


class RecoveryTest(unittest.TestCase):
    def test_independent_inverse_dynamics_and_closed_loop(self):
        model = diag.fit(list(synthetic_train()))
        for key, expected in vars(TRUTH).items():
            self.assertAlmostEqual(getattr(model, key), expected, delta=abs(expected) * .03, msg=key)
        t = np.arange(3000) * .001
        z = np.zeros_like(t)
        s = segment("17_empty_step", "position_step", t, z + 120., z, z,
                    np.where((t > .1) & (t < 1.5), 220., 120.))
        with tempfile.TemporaryDirectory() as tmp:
            core = diag.sysid.CServoCore(Path(tmp))
            q, v, cmd = diag.replay(core, s, TRUTH)
            self.assertGreater(q.max() - q.min(), 90.)
            hold = replace(s, pos_mm=q, vel_mm_s=v, cmd_out=cmd)
            qp, vp, _ = diag.replay(core, hold, model)
            self.assertLess(np.sqrt(np.mean((q - qp) ** 2)), .25)
            self.assertLess(np.sqrt(np.mean((v - vp) ** 2)), 2.)
            # No measured trajectory, current or servo state after initialization.
            for series in (hold.pos_mm, hold.vel_mm_s, hold.cmd_out, hold.integral,
                           hold.ref_pos_mm, hold.meas_effort_si, hold.aux_vel_si):
                series[1:] = np.nan
            q2, v2, _ = diag.replay(core, hold, model)
            np.testing.assert_array_equal(qp, q2)
            np.testing.assert_array_equal(vp, v2)

    def test_holdout_and_reversal_cannot_enter_fit(self):
        train = list(synthetic_train())
        extras = [replace(train[0], kind=k, name=f"{n}_empty_probe",
                          cmd_out=np.full_like(train[0].t, np.nan))
                  for n, k in enumerate(("position_step", "holdout", "reversal"), 17)]
        selected, unseen = diag.split(train + extras)
        self.assertEqual(unseen, extras[:2])
        self.assertEqual(diag.fit(selected), diag.fit(train))
        for s in extras:
            with self.assertRaises(ValueError):
                diag.fit(train + [s])
        with self.assertRaises(ValueError):
            diag.split(train + [replace(extras[0], name="1_empty_other")])


REAL_DATA = Path(os.environ.get("DSD_UPPER_R_DATA", diag.DATA))


@unittest.skipUnless(REAL_DATA.is_dir(), "local r_basic captures unavailable")
class RealCaptureTest(unittest.TestCase):
    def test_frozen_baseline_and_improvement(self):
        report = diag.diagnose(REAL_DATA)
        json.dumps(report, allow_nan=False)
        self.assertEqual(len(report["train"]), 18)
        self.assertEqual(report["holdout"], ["17_empty_r_step_3_10", "18_empty_r_step_50", "19_empty_r_step_150"])
        clean = diag.diagnose(REAL_DATA, exclude_overflow=True)
        self.assertEqual(clean["holdout"], report["holdout"])
        self.assertLess(len(clean["train"]), len(report["train"]))
        self.assertTrue(clean["candidate"]["gate_pass"])
        self.assertFalse({int(n.split("_")[0]) for n in clean["train"]} & set(report["overflow_captures"]))
        b, c = report["baseline"], report["candidate"]
        self.assertAlmostEqual(b["pos_rmse_mm"], 6.256537701535794, places=5)
        self.assertAlmostEqual(b["vel_rmse_mm_s"], 44.61301917118082, places=5)
        self.assertFalse(b["gate_pass"])
        self.assertTrue(c["gate_pass"])
        self.assertFalse(c["bounds"])
        self.assertEqual(len(b["per_trial"]), 22)
        for key in ("pos_rmse_mm", "vel_rmse_mm_s"):
            self.assertLess(c[key], .5 * b[key])
            for name in report["holdout"]:
                self.assertLess(c["per_trial"][name][key], b["per_trial"][name][key])
        e = report["training_evidence"]
        self.assertGreater(e["steady_cmd_slope_ma_per_mm_s"], 0.)
        self.assertLess(e["steady_feedback_slope_ma_per_mm_s"], 0.)
        self.assertGreater(e["median_signed_feedback_above_ceiling_a"], .1)


if __name__ == "__main__":
    unittest.main()
