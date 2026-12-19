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
        from . import lab

        lab.lane({}, 0)
        import twin_lab

        lib = twin_lab.library()
        sil = replay.library(replay.ROOT / "tmp/host/sil/libtwin_replay.so")
        lib.lab_tick.argtypes = [
            ct.c_void_p,
            ct.c_double,
            np.ctypeslib.ndpointer(np.float32, shape=(3, 3)),
            np.ctypeslib.ndpointer(np.float32, shape=(3, 4)),
        ]
        pos = np.array([60, 300, 180], np.float32)
        ctx, ref = (
            lib.lab_create(pos, np.array([-60, 60, 0], np.float32)),
            sil.twin_create(pos),
        )
        self.addCleanup(lib.lab_destroy, ctx)
        self.addCleanup(sil.twin_destroy, ref)
        self.assertTrue(ctx and ref)
        loads = np.array(list(replay.LIFTED.values())).reshape(3, 9)
        block = np.empty((20, 3, 8))
        feedback = np.zeros((3, 3), np.float32)
        feedback[:, 0] = np.round(np.array([-60, 60, 0]) * 4096 / 360) * 360 / 4096
        out = np.empty((3, 4), np.float32)
        for vx in (0, 0.08, 0.1, 0.1, 0.08, 0.04):
            self.assertTrue(sil.twin_step(ref, vx, 1e12, 1, loads, block))
            for row in block:
                self.assertTrue(lib.lab_tick(ctx, vx, feedback, out))
                np.testing.assert_allclose(out, row[:, 2:6], atol=1e-5)
        # Zero-speed packets must keep tracking the measured residual angle
        # through both stops, including the reversal.
        for vx in (0.0, -0.08, 0.0):
            feedback[:, 0] = [-60.82, 62.49, -5.71] if not vx else [-60, 60, 0]
            for _ in range(40):
                self.assertTrue(lib.lab_tick(ctx, vx, feedback, out))
            np.testing.assert_allclose(out[:, 2], feedback[:, 0], atol=0.001)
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
                        measured=np.ones((len(a["drive_t"]), 1, 3, 2)),
                        burst_ticks=np.r_[2900:3805, 14400:15305],
                        burst=np.zeros((1810, 1, 3, 4)),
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
                self.assertTrue((s["current"] == 1).all())
                self.assertEqual(s["burst_current"].shape, (2, 3, 905, 2))
                np.testing.assert_allclose(np.diff(s["burst_t"], axis=2), 0.001)

    def test_signed_current(self):
        from contextlib import ExitStack
        from types import SimpleNamespace

        from . import lab
        from .test_replay import fixture

        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            root = Path(directory)
            lane = lab.lane({"delay_ms": 2, "lag_ms": 3}, 0)
            import twin_lab

            a = fixture()
            np.savez(root / "run.npz", **a)
            (root / "run.json").write_text(
                json.dumps(
                    {
                        "position_deg": [60, 300, 180],
                        "front_local_deg": [-60, 60, 0],
                        "wheel_sign": [1, -1, -1],
                    }
                )
            )
            lab.prepare(root / "run.npz", root, [lane], False, False, 4)
            job = json.loads((root / "batch.json").read_text())
            with patch.object(twin_lab, "job", job, create=True):
                m = twin_lab.Manual(stack, [lane], root, 26000)
                feedback = np.array([[[-60, 0, 0], [60, 0, 0], [0, 0, 0]]], np.float32)
                odom = SimpleNamespace(pose=np.zeros((1, 3)))
                for tick in range(3805):
                    m.step(tick, None, odom, feedback)
                self.assertFalse(m.failed.any())
                x = m.burst[:905, 0, :, :2]
                y = m.burst[:905, 0, :, 2:]
                self.assertLess(x.min(), 0)
                self.assertGreater(x.max(), 0)
                np.testing.assert_allclose(y[2:], 0.75 * y[1:-1] + 0.25 * x[:-2])
