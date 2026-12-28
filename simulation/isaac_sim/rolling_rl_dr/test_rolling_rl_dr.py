"""Unit tests for rolling_rl_dr: reproducibility, safety guards, taper, and schema."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from fast_four_ball import TARGETS, Robot
from rolling.contact import opening
from rolling.contact_trials import records
from rolling.driveby import NAMES, Options, run as driveby_run
from rolling.driveby_trials import Passive
from rolling.intercept import MovingFeedback
from rolling.running_guard import Audit
from rolling.sequence import Reference
from upper_sysid import CServoCore

from rolling_rl_dr.features import ARM_FEATURES, PLANNER_FEATURES, arm_observation, planner_observations
from rolling_rl_dr.policy import (
    ARM_DESCEND_TAPER_LOW,
    ARM_SHAPES,
    PLANNER_SHAPES,
    ArmPolicy,
    PlannerPolicy,
    arm_limit,
    load_bundle,
    save_bundle,
)
from rolling_rl_dr.runner import run_episode

REPO_ROOT = Path(__file__).resolve().parents[3]
POLICIES_DIR = Path(__file__).resolve().parent / "policies"


def _dummy_layers():
    rng = np.random.default_rng(7)
    p = [
        (rng.normal(0, 0.1, w).astype(np.float32), rng.normal(0, 0.05, b).astype(np.float32))
        for w, b in PLANNER_SHAPES
    ]
    a = [(rng.normal(0, 0.1, w).astype(np.float32), None) for w, _ in ARM_SHAPES]
    return p, a


class TestPolicyContract(unittest.TestCase):
    def test_bundle_roundtrip_and_determinism(self):
        p, a = _dummy_layers()
        with TemporaryDirectory() as td:
            path = Path(td) / "bundle.json"
            save_bundle(path, p, a, seed=99)
            p2, a2, meta = load_bundle(path)
            self.assertEqual(meta["seed"], 99)
            obs = np.linspace(-1.0, 1.0, len(PLANNER_FEATURES), dtype=np.float32)[None, :]
            out1 = PlannerPolicy(p).act(obs, has_common=False)
            out2 = PlannerPolicy(p2).act(obs, has_common=False)
            np.testing.assert_allclose(out1["v_scale"], out2["v_scale"], atol=1e-6)
            np.testing.assert_allclose(out1["cost_bias"], out2["cost_bias"], atol=1e-6)
            self.assertEqual(out1["early_camera"], out2["early_camera"])

    def test_bundle_rejects_bad_schema(self):
        p, a = _dummy_layers()
        with TemporaryDirectory() as td:
            path = Path(td) / "bad.json"
            save_bundle(path, p, a)
            text = path.read_text().replace("dr-pickup-ppo-1", "wrong-format")
            path.write_text(text)
            with self.assertRaises(ValueError):
                load_bundle(path)

    def test_arm_taper_zero_near_contact(self):
        self.assertEqual(arm_limit("seat", 0.0), 0.0)
        self.assertEqual(arm_limit("probe", 0.02), 0.0)
        self.assertEqual(arm_limit("lift", 0.05), 0.0)
        self.assertEqual(arm_limit("descend", 0.001), 0.0)
        self.assertEqual(arm_limit("descend", ARM_DESCEND_TAPER_LOW), 0.0)
        self.assertGreater(arm_limit("descend", 0.030), 0.0)
        self.assertGreater(arm_limit("align", 0.075), 0.0)

        _, a = _dummy_layers()
        ap = ArmPolicy(a)
        fb = MovingFeedback(
            xy=np.array([1.0, 2.0]),
            velocity=np.array([0.05, 0.0]),
            gap=0.003,
            generation=(1, 1, 0),
            clearance=0.010,
            stopped=False,
            permitted=True,
            pose=np.array([0.8, 1.9, -1.0]),
            twist=np.array([0.1, 0.0, 0.2]),
            stamp=5.0,
        )
        ref = Reference(xy=np.array([1.003, 2.002]), velocity=np.array([0.06, 0.01]), gap=0.0, suction=True)
        dv = ap(5.0, fb, ref, -1.9, "descend")
        np.testing.assert_array_equal(dv, np.zeros(2))

    def test_arm_observation_bounds(self):
        fb = MovingFeedback(
            xy=np.array([0.0, 0.0]),
            velocity=np.array([0.0, 0.0]),
            gap=0.50,
            generation=(1, 1, 0),
            clearance=0.010,
            stopped=False,
            permitted=True,
            pose=np.array([0.0, 0.0, 0.0]),
            twist=np.array([0.0, 0.0, 0.0]),
            stamp=1.0,
        )
        ref = Reference(xy=np.array([10.0, -10.0]), velocity=np.array([5.0, -5.0]), gap=0.0, suction=False)
        x, axes = arm_observation(fb, ref, 0.0, "align")
        self.assertEqual(x.shape, (len(ARM_FEATURES),))
        self.assertTrue(np.isfinite(x).all())
        self.assertLessEqual(float(np.abs(x).max()), 3.0)
        np.testing.assert_allclose(axes @ axes.T, np.eye(2), atol=1e-6)


class TestSafetyGuardsAndReproducibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lib = os.environ.get("UPPER_ARM_PATH")
        if not lib or not Path(lib).is_file():
            default_lib = REPO_ROOT / "tmp/rl-dr-work/host/libupper_arm_path.so"
            if default_lib.is_file():
                lib = str(default_lib)
        cls.lib_path = lib
        cls.dev_npz = REPO_ROOT / "tmp/rl-dr-work/dev/push-281301.npz"

    def _make_trial(self, index: int = 1):
        robot = Robot(Path(self.lib_path))
        start = opening()[0].pose[-1]
        setup = np.array([robot.field.supplies[n] for n in NAMES])
        for name in TARGETS:
            setup[NAMES.index(name)] = robot.camp + [0, 0, 0.18]
        items = list(records(self.dev_npz))
        _, _, xyz = items[index]
        rows = np.tile(setup, (len(xyz), 1, 1))
        rows[:, :3] = xyz
        return robot, start, rows

    def test_zero_policy_matches_driveby(self):
        if not self.lib_path or not self.dev_npz.is_file():
            self.skipTest("libupper_arm_path.so or dev npz not present")
        robot, start, rows = self._make_trial(1)
        opts = Options(seed=28130101, latency=0.042, phase=0.01, adaptive=True)
        with TemporaryDirectory() as td:
            core = CServoCore(Path(td))
            f1 = Passive(robot, rows)
            f1.reset()
            q1 = driveby_run(f1, robot, start, core, options=opts, paired=True, audit=Audit(robot))
            f2 = Passive(robot, rows)
            f2.reset()
            q2 = run_episode(f2, robot, start, core, options=opts, paired=True, audit=Audit(robot), use_fast=True)
            self.assertEqual(q1["success"], q2["success"])
            self.assertEqual(q1["reason"], q2["reason"])
            self.assertEqual(q1["final"], q2["final"])

    def test_selected_policy_preserves_all_fault_guards(self):
        selected = POLICIES_DIR / "selected.json"
        if not self.lib_path or not self.dev_npz.is_file() or not selected.is_file():
            self.skipTest("selected.json, libupper_arm_path.so, or dev npz not present")
        p_layers, a_layers, _ = load_bundle(selected)
        robot, start, rows = self._make_trial(1)
        faults = (
            "stop",
            "generation",
            "empty",
            "wrong_colour",
            "occlusion",
            "ambiguous",
            "no_lidar",
            "no_candidate",
        )
        with TemporaryDirectory() as td:
            core = CServoCore(Path(td))
            for fault in faults:
                opts = Options(seed=28130101, latency=0.042, phase=0.01, adaptive=True, fault=fault)
                field = Passive(robot, rows)
                field.reset()
                q = run_episode(
                    field,
                    robot,
                    start,
                    core,
                    options=opts,
                    audit=Audit(robot),
                    planner_policy=PlannerPolicy(p_layers),
                    arm_policy=ArmPolicy(a_layers),
                    paired=True,
                    use_fast=True,
                )
                self.assertFalse(q["success"], f"fault={fault} must never succeed")

    def test_selected_policy_reproducible(self):
        selected = POLICIES_DIR / "selected.json"
        if not self.lib_path or not self.dev_npz.is_file() or not selected.is_file():
            self.skipTest("selected.json, libupper_arm_path.so, or dev npz not present")
        p_layers, a_layers, _ = load_bundle(selected)
        robot, start, rows = self._make_trial(1)
        opts = Options(seed=28130101, latency=0.042, phase=0.01, adaptive=True)
        with TemporaryDirectory() as td:
            core = CServoCore(Path(td))
            res = []
            for _ in range(2):
                field = Passive(robot, rows)
                field.reset()
                res.append(
                    run_episode(
                        field,
                        robot,
                        start,
                        core,
                        options=opts,
                        audit=Audit(robot),
                        planner_policy=PlannerPolicy(p_layers),
                        arm_policy=ArmPolicy(a_layers),
                        paired=True,
                        use_fast=True,
                    )
                )
            self.assertEqual(res[0]["success"], res[1]["success"])
            self.assertEqual(res[0]["peak_error_mm"], res[1]["peak_error_mm"])
            self.assertEqual(res[0]["contact_error_mm"], res[1]["contact_error_mm"])


if __name__ == "__main__":
    unittest.main()
