import math
import os
import runpy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.fullrate.repeat_plan import CENTRAL, ODOM, check_identity, repeated_plan
from tools.fullrate.rpm_trials import profile_source


class Repeat(unittest.TestCase):
    def test_change_of_boot_or_tag(self):
        s = SimpleNamespace(
            boot=4, tag=CENTRAL, peer_mask=15, peers=[0, 1, 2, 3, 4, 5, 5, 5, ODOM, 15]
        )
        before = check_identity(s, 5, None)
        s.peers[2] += 1
        with self.assertRaises(RuntimeError):
            check_identity(s, 5, before)
        with self.assertRaises(RuntimeError):
            check_identity(s, 6, None)

    @unittest.skipUnless(os.getenv("DSD_TRIAL_SOURCE"), "needs pinned ROS host tree")
    def test_plan(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "profile.py"
            path.write_text(profile_source(Path(os.environ["DSD_TRIAL_SOURCE"]), 30))
            env = runpy.run_path(str(path))
        plan = repeated_plan(env["Plan"], env["relative"])
        for problem in ("none", "angle", "offset", "hold", "gap"):
            trial = plan()
            phases = []
            failure = None
            for tick in range(5000):
                t = tick * 0.02
                p = trial.part
                x, yaw, wheel = p.target, 0.0, 0.0
                if p.phase in ("out", "back"):
                    x = env["profile"](t - p.since)[0]
                    if p.phase == "back":
                        x = 0.8 - x
                if p.phase == "home" and trial.index == 2:
                    if problem == "angle":
                        yaw = math.radians(2.1)
                    if problem == "offset":
                        x = 0.031
                    if problem == "hold":
                        wheel = 3.01
                    if problem == "gap":
                        t += 0.2
                if not phases or phases[-1] != p.phase:
                    phases.append(p.phase)
                try:
                    v = trial.update(t, (0, x, 0, yaw, 0, 0, 0), (0, wheel, 0))
                except RuntimeError as err:
                    failure = err
                    break
                self.assertLessEqual(abs(v), env["SPEED"])
                if trial.done:
                    break
            if problem == "none":
                self.assertIsNone(failure)
                self.assertTrue(trial.done)
                self.assertEqual(
                    phases, ["start"] + ["out", "turn", "back", "home"] * 3
                )
            else:
                self.assertIsNotNone(failure)
                self.assertEqual(len(trial.rounds), 1)
            with self.assertRaises(RuntimeError):
                trial.update(t + 0.02, (0,) * 7, (0,) * 3)
