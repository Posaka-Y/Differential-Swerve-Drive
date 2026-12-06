"""Offline checks for the four opening releases and trench handoff."""

import json
import math
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from opening_four_ball import PLAN, TARGETS, validate_route
from opening_to_trench_chain import (
    RECORDING,
    ROOT,
    SNAPSHOT,
    WORK,
    ReleaseClearance,
    release_frames,
    snapshot_clearance,
    verify_trench_handoff,
)


class OpeningToTrenchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        WORK.mkdir(parents=True, exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir=WORK)
        cls.addClassCleanup(folder.cleanup)
        cls.library = Path(folder.name) / "arm.so"
        source = ROOT / "firmware/upper_body/arm_path.c"
        subprocess.run(
            ["cc", "-shared", "-fPIC", "-O2", str(source), "-lm", "-o", str(cls.library)],
            check=True,
            env=dict(os.environ, TMPDIR=folder.name),
        )
        cls.plan = json.loads(PLAN.read_text())
        cls.frame = json.loads(SNAPSHOT.read_text())

    def test_three_release_clearances(self):
        frames = release_frames(RECORDING / "trace.jsonl")
        summary = json.loads((RECORDING / "summary.json").read_text())
        heights = {item["ball"]: item["rim_clearance_mm"] for item in summary["releases"]}
        for action in self.plan["route"]:
            name = action["ball"]
            with self.subTest(ball=name):
                frame = frames[name]
                release = ReleaseClearance(
                    snapshot_clearance(self.library, frame), action,
                    self.plan["release_sites"][name], frame, heights[name],
                )
                nominal = release.evaluate()
                self.assertGreater(nominal["horizontal_mm"], 0.)
                self.assertTrue(nominal["cad_clear"])
                self.assertAlmostEqual(nominal["height_mm"], 5.4, delta=0.05)
                for perturbation in (
                    {"x_mm": 8.}, {"y_mm": 8.}, {"yaw_deg": 1.},
                    {"theta_deg": 1.}, {"r_mm": -5.},
                ):
                    shifted = release.evaluate(**perturbation)
                    self.assertEqual(shifted["height_mm"], nominal["height_mm"])
                    self.assertNotAlmostEqual(shifted["horizontal_mm"], nominal["horizontal_mm"])
                sag = release.evaluate(z_sag_mm=1.)
                self.assertAlmostEqual(sag["height_mm"], nominal["height_mm"] - 1.)
                self.assertGreater(sag["height_mm"], 0.)
                self.assertAlmostEqual(sag["horizontal_mm"], nominal["horizontal_mm"], places=5)
                self.assertFalse(sag["cad_clear"])

    def test_trench_handoff(self):
        self.assertEqual(self.frame["phase"], "complete")
        self.assertEqual(tuple(self.frame["stored"]), TARGETS)
        result = verify_trench_handoff(self.library, self.frame)
        self.assertEqual(result["status"], "ready")
        self.assertTrue(result["steer_assumed"])
        self.assertEqual(result["assumed_steer_deg"], [-90.] * 3)
        self.assertEqual(result["entry_mode"], "reverse")
        trajectory = result["trajectory"]
        x, y, yaw = self.frame["pose"]
        np.testing.assert_allclose(
            trajectory["pose_xy_rad"][0], [x, y, math.radians(yaw)], rtol=0, atol=1e-6
        )
        np.testing.assert_allclose(trajectory["wheel_rpm"][-1], np.zeros(3), atol=1e-8)
        self.assertTrue(result["checks"]["approach_clear"])
        self.assertTrue(result["verified"])
        self.assertIs(result["handoff"]["contact_verified"], False)
        self.assertEqual(result["handoff"]["outcome"], "待機姿勢到達（接触未検証）")

    def test_red11_short_plan(self):
        short = json.loads(PLAN.with_name("opening_four_ball_plan_red11_short.json").read_text())
        validate_route(short)
        self.assertEqual(short["start"], self.plan["start"])
        self.assertEqual(short["release_sites"], self.plan["release_sites"])
        self.assertEqual(short["route"][:-1], self.plan["route"][:-1])
        current, candidate = self.plan["route"][-1], short["route"][-1]
        for key in ("pickup", "deposit"):
            self.assertEqual(candidate[key], current[key])
        for old, new in zip(current["legs"], candidate["legs"], strict=True):
            old_length, new_length = (
                sum(math.dist(a[:2], b[:2]) for a, b in zip(path, path[1:]))
                for path in (old["path"], new["path"])
            )
            self.assertLess(new_length, old_length)


if __name__ == "__main__":
    unittest.main()
