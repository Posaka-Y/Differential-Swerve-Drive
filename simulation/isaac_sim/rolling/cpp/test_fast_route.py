"""Equivalence, performance benchmark, and async 1 ms SIL tests for C++ route selection."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

CPP_DIR = Path(__file__).resolve().parent
ISAAC_DIR = CPP_DIR.parents[1]
REPO_DIR = ISAAC_DIR.parents[1]
sys.path.insert(0, str(ISAAC_DIR))
sys.path.insert(0, str(REPO_DIR))

from fast_four_ball import Robot
from rolling.approach import SCAN_END, scan_path
from rolling.contact import opening
from rolling.driveby import Options, run
from rolling.driveby_trials import Passive
from rolling.fast_route import AsyncRouteWorker, choose_fast
from rolling.lidar_tracks import ScanTracks
from rolling.running_guard import Audit
from rolling.search_route import choose
from upper_sysid import CServoCore


def _ensure_upper_arm_lib(folder: Path) -> Path:
    env = os.environ.get("UPPER_ARM_PATH")
    if env and Path(env).is_file():
        return Path(env)
    subprocess.run(["cmake", "-S", str(ISAAC_DIR), "-B", str(folder)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(
        ["cmake", "--build", str(folder), "--target", "upper_arm_path", "-j4"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    return folder / "libupper_arm_path.so"


def _make_tracks(balls, *, lost_balls=()):
    tracks = ScanTracks()
    for k in range(42):
        t = 0.75 + k * 0.025
        hits = []
        for p, v in balls:
            hits.append((t, np.array(p, dtype=float) + t * np.array(v, dtype=float)))
        if k < 20:
            for p, v in lost_balls:
                hits.append((t, np.array(p, dtype=float) + t * np.array(v, dtype=float)))
        tracks.update(t, hits)
    return tracks


def generate_288_scenarios(seed: int = 20261228):
    """Generate 288 deterministic, diverse multi-ball & edge-case scenarios."""
    rng = np.random.default_rng(seed)
    scenarios = []
    # Include canonical scenarios first
    canonical = [
        ("stopped_center", [((1.34, 1.53), (0.0, 0.0))], (), False),
        ("moving_diag", [((1.206, 1.49), (0.028, 0.035))], (), False),
        ("moving_diag_early", [((1.206, 1.49), (0.028, 0.035))], (), True),
        ("return_lane", [((0.788, 1.789), (0.0, 0.041))], (), False),
        ("return_lane_early", [((0.788, 1.789), (0.0, 0.041))], (), True),
        (
            "multi_ball_crowded",
            [((0.78, 1.75), (0.01, 0.03)), ((1.20, 1.50), (0.025, 0.03)), ((1.55, 1.85), (-0.02, 0.01))],
            (),
            False,
        ),
        (
            "outside_incoming",
            [((0.88, 1.55), (0.005, 0.04)), ((0.95, 1.95), (0.0, 0.0))],
            (),
            False,
        ),
        (
            "with_lost_obstacle",
            [((1.25, 1.48), (0.015, 0.02))],
            [((1.10, 1.90), (0.0, 0.01))],
            False,
        ),
    ]
    scenarios.extend(canonical)

    # Fill up to 288 diverse contact-trial-like scenarios
    while len(scenarios) < 288:
        idx = len(scenarios)
        regime = idx % 6
        reserve = (idx % 4 == 0)
        balls = []
        lost = []
        if regime == 0:
            # Single moving ball in main field
            x = rng.uniform(0.45, 1.65)
            y = rng.uniform(0.65, 2.05)
            vx = rng.uniform(-0.045, 0.045)
            vy = rng.uniform(-0.035, 0.055)
            balls.append(((x, y), (vx, vy)))
        elif regime == 1:
            # 2-ball scattered contact
            for _ in range(2):
                x = rng.uniform(0.35, 1.70)
                y = rng.uniform(0.55, 2.15)
                vx = rng.uniform(-0.04, 0.04)
                vy = rng.uniform(-0.03, 0.05)
                balls.append(((x, y), (vx, vy)))
        elif regime == 2:
            # 3-ball crowded contact (hardest for route search)
            for _ in range(3):
                x = rng.uniform(0.30, 1.72)
                y = rng.uniform(0.50, 2.20)
                vx = rng.uniform(-0.04, 0.04)
                vy = rng.uniform(-0.03, 0.05)
                balls.append(((x, y), (vx, vy)))
        elif regime == 3:
            # Wall-adjacent / edge / corner ball + optional blocker
            x = rng.choice([rng.uniform(0.18, 0.45), rng.uniform(1.55, 1.82)])
            y = rng.uniform(0.40, 2.25)
            vx = rng.uniform(-0.02, 0.02)
            vy = rng.uniform(-0.02, 0.04)
            balls.append(((x, y), (vx, vy)))
            if rng.random() < 0.6:
                balls.append(((rng.uniform(0.6, 1.4), rng.uniform(1.1, 2.1)), (0.0, rng.uniform(-0.01, 0.03))))
        elif regime == 4:
            # Incoming ball near original row (outside sweep regime)
            x = rng.uniform(0.65, 1.15)
            y = rng.uniform(1.30, 1.85)
            vx = rng.uniform(-0.015, 0.02)
            vy = rng.uniform(0.01, 0.05)
            balls.append(((x, y), (vx, vy)))
            balls.append(((x + rng.uniform(-0.15, 0.20), y + rng.uniform(0.25, 0.50)), (0.0, 0.0)))
        else:
            # Stopped + occluded lost obstacle
            for _ in range(rng.integers(1, 4)):
                balls.append(((rng.uniform(0.40, 1.65), rng.uniform(0.60, 2.10)), (0.0, 0.0)))
            lost.append(((rng.uniform(0.60, 1.40), rng.uniform(1.20, 2.20)), (0.0, 0.01)))

        # Ensure initial separation so distinct() doesn't merge balls unexpectedly
        ok = True
        for i in range(len(balls)):
            for j in range(i + 1, len(balls)):
                if np.linalg.norm(np.array(balls[i][0]) - np.array(balls[j][0])) < 0.09:
                    ok = False
        if not ok:
            continue
        scenarios.append((f"case_{idx:03d}_r{regime}", balls, lost, reserve))
    return scenarios


class TestFastRoute(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        folder = Path(cls._tmp.name)
        lib = _ensure_upper_arm_lib(folder)
        cls.robot = Robot(lib)
        cls.core = CServoCore(folder)
        cls.start = opening()[0].pose[-1]
        cls.scout = scan_path(cls.start, wide=True)

    def _assert_plans_equal(self, name, py_res, cpp_res):
        py_tr, py_plan = py_res
        cpp_tr, cpp_plan = cpp_res
        self.assertEqual(py_plan is None, cpp_plan is None, f"{name}: feasibility mismatch")
        if py_plan is None:
            return
        self.assertEqual(py_tr.key, cpp_tr.key, f"{name}: selected track key mismatch")
        self.assertAlmostEqual(py_plan.angle, cpp_plan.angle, places=12, msg=f"{name}: angle")
        self.assertAlmostEqual(py_plan.spin, cpp_plan.spin, places=12, msg=f"{name}: spin")
        self.assertAlmostEqual(py_plan.focus, cpp_plan.focus, places=12, msg=f"{name}: focus")
        self.assertAlmostEqual(py_plan.exit, cpp_plan.exit, places=12, msg=f"{name}: exit")
        self.assertAlmostEqual(py_plan.gate, cpp_plan.gate, places=12, msg=f"{name}: gate")
        self.assertAlmostEqual(py_plan.end, cpp_plan.end, places=12, msg=f"{name}: end")
        self.assertEqual(py_plan.via is None, cpp_plan.via is None, f"{name}: via presence")

        stamps = np.linspace(0.0, py_plan.end, 120)
        for order in range(3):
            py_vals = np.array([py_plan(float(t), order) for t in stamps])
            cpp_vals = np.array([cpp_plan(float(t), order) for t in stamps])
            np.testing.assert_allclose(
                cpp_vals, py_vals, atol=1e-9, rtol=1e-9, err_msg=f"{name}: order={order}"
            )

    def test_288_conditions_exact_equivalence(self):
        scenarios = generate_288_scenarios()
        self.assertEqual(len(scenarios), 288)
        feasible_count = 0
        via_count = 0
        for name, balls, lost, reserve in scenarios:
            tracks = _make_tracks(balls, lost_balls=lost)
            py_res = choose(self.scout, tracks, self.robot, SCAN_END, reserve_motion=reserve)
            cpp_res = choose_fast(self.scout, tracks, self.robot, SCAN_END, reserve_motion=reserve)
            self._assert_plans_equal(name, py_res, cpp_res)
            if cpp_res[1] is not None:
                feasible_count += 1
                if cpp_res[1].via is not None:
                    via_count += 1
        self.assertGreater(feasible_count, 50)
        self.assertGreater(via_count, 0)

    def test_plan_update_compatibility(self):
        tracks = _make_tracks([((1.34, 1.53), (0.0, 0.0))])
        py_tr, py_plan = choose(self.scout, tracks, self.robot, SCAN_END)
        cpp_tr, cpp_plan = choose_fast(self.scout, tracks, self.robot, SCAN_END)
        self.assertIsNotNone(py_plan)
        self.assertIsNotNone(cpp_plan)
        shifted = replace(py_tr.cue, xy=py_tr.cue.xy + [0.003, -0.002])
        self.assertEqual(
            py_plan.update(2.4, py_plan.focus, shifted),
            cpp_plan.update(2.4, cpp_plan.focus, shifted),
        )
        for t in (2.0, 3.0, py_plan.focus, py_plan.exit, py_plan.gate):
            np.testing.assert_allclose(cpp_plan(t), py_plan(t), atol=1e-9)

    def test_end_to_end_driveby_with_choose_fast(self):
        xyz = np.tile([6.5, 6.2, 0.0325], (2201, 15, 1))
        xyz[:, 0, :2] = np.array([1.206, 1.49]) + np.outer(0.01 * np.arange(len(xyz)), [0.028, 0.035])
        plant_py = Passive(self.robot, xyz)
        plant_py.reset()
        q_py = run(
            plant_py, self.robot, self.start, self.core, options=Options(adaptive=True), audit=Audit(self.robot)
        )
        plant_cpp = Passive(self.robot, xyz)
        plant_cpp.reset()
        with patch("rolling.transfer.choose", choose_fast):
            q_cpp = run(
                plant_cpp,
                self.robot,
                self.start,
                self.core,
                options=Options(adaptive=True),
                audit=Audit(self.robot),
            )
        self.assertTrue(q_py["success"] and q_cpp["success"])
        self.assertEqual(q_py["target"], q_cpp["target"])
        self.assertEqual(q_py["events"], q_cpp["events"])
        np.testing.assert_allclose(q_py["end_pose"], q_cpp["end_pose"], atol=1e-9)

    def test_python_async_worker_nonblocking(self):
        tracks = _make_tracks(
            [((0.78, 1.75), (0.01, 0.03)), ((1.20, 1.50), (0.025, 0.03)), ((1.55, 1.85), (-0.02, 0.01))]
        )
        with AsyncRouteWorker(self.robot) as worker:
            t0 = time.perf_counter()
            accepted = worker.submit(42, self.scout, tracks, SCAN_END)
            submit_ms = (time.perf_counter() - t0) * 1000.0
            self.assertTrue(accepted)
            self.assertLess(submit_ms, 2.0)

            deadline = time.perf_counter() + 2.0
            got = None
            while time.perf_counter() < deadline:
                got = worker.poll()
                if got is not None:
                    break
                time.sleep(0.0005)
            self.assertIsNotNone(got)
            rid, track, plan, meta = got
            self.assertEqual(rid, 42)
            self.assertLess(meta.solve_us / 1000.0, 10.0)

    def test_cpp_1ms_async_sil_binary(self):
        bench_bin = CPP_DIR / "build" / "rolling_route_sil_bench"
        self.assertTrue(bench_bin.is_file(), f"Missing {bench_bin}")
        proc = subprocess.run([str(bench_bin)], capture_output=True, text=True, check=True)
        self.assertIn('"overruns_1ms": 0', proc.stdout)


if __name__ == "__main__":
    unittest.main()
