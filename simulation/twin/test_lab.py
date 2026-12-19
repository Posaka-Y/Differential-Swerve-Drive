import ctypes as ct
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from . import replay


class TestLab(unittest.TestCase):
    def test_locked_rotors(self):
        lib = replay.library(replay.ROOT / "tmp/host/sil/libtwin_lab.so")
        sil = replay.library(replay.ROOT / "tmp/host/sil/libtwin_replay.so")
        lib.lab_tick.argtypes = [
            ct.c_void_p,
            ct.c_double,
            np.ctypeslib.ndpointer(np.float32, shape=(3, 3)),
            np.ctypeslib.ndpointer(np.float32, shape=(3, 4)),
        ]
        pos = np.array([60, 300, 180], np.float32)
        ctx, ref = lib.twin_create(pos), sil.twin_create(pos)
        self.addCleanup(lib.twin_destroy, ctx)
        self.addCleanup(sil.twin_destroy, ref)
        self.assertTrue(ctx and ref)
        loads = np.array(list(replay.LIFTED.values())).reshape(3, 9)
        block = np.empty((20, 3, 8))
        feedback = np.zeros((3, 3), np.float32)
        feedback[:, 0] = np.round(np.array([-60, 60, 0]) * 4096 / 360) * 360 / 4096
        out = np.empty((3, 4), np.float32)
        for vx in (0, 0.08, 0.1, 0, -0.1, 0):
            self.assertTrue(sil.twin_step(ref, vx, 1e12, 1, loads, block))
            for row in block:
                self.assertTrue(lib.lab_tick(ctx, vx, feedback, out))
                np.testing.assert_allclose(out, row[:, 2:6], atol=1e-5)
        feedback[0, 2] = np.nan
        self.assertFalse(lib.lab_tick(ctx, 0, feedback, out))

    def test_schedule_and_export(self):
        from . import lab
        from .test_replay import fixture

        a = fixture()
        a["cmd_t"] += 5
        for k in ("imu_t", "drive_t", "odom_t"):
            a[k] = a[k].copy()
        meta = {
            "position_deg": [60, 300, 180],
            "front_local_deg": [-60, 60, 0],
            "wheel_sign": [1, -1, -1],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            np.savez(root / "run.npz", **a)
            (root / "run.json").write_text(json.dumps(meta))

            def simulate(folder):
                job = json.loads((folder / "batch.json").read_text())
                n = round(job["duration_s"] * 1000) + 1
                t = np.arange(n) * 0.001
                pose = np.column_stack((t * 0.1, t * 0, t * 0))[:, None, :]
                trace = np.column_stack((t, t * 100, t * 0, t * 0))[::10]
                with np.load(folder / "schedule.npz") as schedule:
                    np.savez(
                        folder / "batch.npz",
                        info=json.dumps({"failed": [False]}),
                        failed=[False],
                        trace=trace[None],
                        odom=pose,
                        drive=np.zeros((len(a["drive_t"]), 1, 3, 6)),
                        gyro_z_rad_s=np.zeros((1, n)),
                        cmd=schedule["vx"][:, None],
                    )

            with patch.object(lab, "launch", simulate):
                files = lab.evaluate(
                    root / "run.npz", [{"name": "bad", "lag_ms": -1}, {}], root / "out"
                )
            self.assertIsNone(files[0])
            self.assertIn("lag_ms", (root / "out/bad/run.json").read_text())
            with np.load(files[1]) as s:
                np.testing.assert_allclose(s["floor_pose"], s["odom_pose"], atol=1e-7)
                np.testing.assert_allclose(s["odom_twist"][1:, 0], 0.1)
                np.testing.assert_allclose(s["cmd_twist"], a["cmd_twist"])
                self.assertTrue(np.isnan(s["current"]).all())
