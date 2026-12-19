import unittest

import numpy as np

from . import replay, score


def fixture():
    t = np.arange(0, 26, 0.02)
    phase = np.select(
        [t < 3, t < 11.26, t < 14.5, t < 22.76],
        ["start", "out", "turn", "back"],
        "home",
    )
    v = np.where(
        phase == "out", replay.SPEED, np.where(phase == "back", -replay.SPEED, 0.0)
    )
    cmd = np.column_stack([v, t * 0, t * 0])
    return {
        "cmd_t": t,
        "phase": phase,
        "cmd_twist": cmd,
        "drive_t": t,
        "odom_t": t,
        "imu_t": t,
        "wheel_rad_s": v[:, None] * [1, -1, -1] / 0.0325,
        "steer_rad": np.tile(np.deg2rad([-60, 60, 0]), (len(t), 1)),
        "odom_twist": cmd.copy(),
        "odom_pose": np.cumsum(cmd, axis=0) * 0.02,
        "gyro_z": t * 0,
        "accel": cmd[:, :2] * 0,
        "scan_t": t,
        "cross_t": t,
        "scan": np.zeros((len(t), 1)),
        "cross": np.zeros((len(t), 4)),
    }


class TestReplay(unittest.TestCase):
    def test_score(self):
        a = fixture()
        self.assertEqual(score.compare(a, a)[0]["decision"], "合格")
        b = dict(a, odom_twist=np.roll(a["odom_twist"], 4, axis=0))
        r = score.compare(a, b)[0]
        self.assertAlmostEqual(r["back"]["lag_error_ms"], 80)
        self.assertEqual(r["decision"], "棄却")
        self.assertEqual(score.ranking([1, 3], [3, 1], 2)["status"], "区別できない")
        self.assertEqual(score.ranking([1, 3], [3, 1])["mmrv_rpm"], 2)
        self.assertIsNone(score.ranking([1, 1], [3, 1])["srcc"])

    def test_plant(self):
        lib = replay.library(replay.ROOT / "tmp/host/sil/libtwin_replay.so")
        meta = {
            "position_deg": [60, 300, 180],
            "front_local_deg": [-60, 60, 0],
            "wheel_sign": [1, -1, -1],
        }

        def run(scale):
            return replay.simulate(
                fixture(),
                meta,
                lib,
                dict(replay.DEFAULTS, inertia_scale=scale),
                False,
                4,
            )

        a = run(1)
        b = run(5)
        self.assertGreater(score.compare(a, b)[0]["out"]["wheel_rmse_rpm"], 0.1)
        self.assertTrue(np.all(np.sign(a["wheel_rad_s"][300]) == [1, -1, -1]))
        self.assertTrue(np.isnan(a["scan"]).all())

    def test_feedback(self):
        lib = replay.library(replay.ROOT / "tmp/host/sil/libtwin_replay.so")
        meta = {
            "position_deg": [60, 300, 180],
            "front_local_deg": [-60, 60, 0],
            "wheel_sign": [1, -1, -1],
        }
        a = fixture()
        a["cmd_twist"][:, 1:] = np.nan
        base = replay.simulate(a, meta, lib, replay.DEFAULTS, True, 4)
        biased = replay.simulate(
            a, meta, lib, dict(replay.DEFAULTS, odom_scale_out=1.02), True, 4
        )
        self.assertLess(
            score.home(biased, "floor_pose") - score.home(base, "floor_pose"), -10
        )
        self.assertTrue(np.isnan(base["current"]).all())
        self.assertLessEqual(abs(base["cmd_twist"][:, 0]).max(), replay.SPEED)
        self.assertGreater(abs(biased["cmd_twist"] - base["cmd_twist"]).max(), 0.001)

    def test_missing_and_gap(self):
        a = fixture()
        b = fixture()
        b["wheel_rad_s"][:, 2] = np.nan
        self.assertEqual(score.compare(a, b)[0]["decision"], "判定不能")
        t = np.array([0.0, 1.0, 2.0, 9.0, 10.0])
        self.assertTrue(np.isnan(score.sample(t, t, 5.0)))
