"""No robot, ROS, Blender or running simulator. Full camera/PhysX tests are in rolling.study."""

import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from functools import partial
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from fast_four_ball import Robot
from perception.test_occluded_ball import picture
from pickup_descent_gate import Odom, Pose
from rolling.arm import DOCK, Arm
from rolling.bench import GENERATION as GEN
from rolling.bench import Sphere, trial
from rolling.sequence import Exposure, Feedback, Pickup, Track
from rolling.servo import ServoArm
from rolling.study import NOMINAL
from rolling.vision import camera_exposure, measure
from upper_sysid import CServoCore

HOME = np.array([0.425, 0.0])
VELOCITY = np.array([0.030, -0.010])
STILL = Feedback(HOME, np.zeros(2), 0.075, GEN, 0.010)


def clear(*_):
    return None


def shot(t, point=HOME, **kwargs):
    return replace(Exposure(t, GEN, (point,), HOME, 0.075), **kwargs)


class Tracking(unittest.TestCase):
    def test_velocity_and_projection_are_on_exposure_clock(self):
        track = Track(HOME)
        times = [0.0, 0.036, 0.060, 0.11, 0.14, 0.172, 0.20, 0.234, 0.27, 0.30]
        for t in times:
            self.assertIsNone(track.observe(shot(t, HOME + t * VELOCITY)))
        self.assertTrue(track.ready)
        np.testing.assert_allclose(track.velocity, VELOCITY, atol=1e-12)
        np.testing.assert_allclose(track.at(1.35), HOME + 1.35 * VELOCITY, atol=1e-12)

    def test_repeated_frame_never_counts_as_new(self):
        run = Pickup(HOME, GEN)
        for i in range(12):
            self.assertIsNone(run.tick(i / 100, STILL, shot(0.0) if not i else None, clear))
        self.assertEqual(run.reason, "stale")
        self.assertIsNone(run.tick(0.12, STILL, shot(0.12), clear))
        self.assertEqual(run.phase, "skip")

    def test_abort_latches_on_invalid_evidence(self):
        cases = [
            (shot(0.0), "non_monotonic"),
            (shot(0.02), "stale"),
            (shot(0.01, np.array([0.42, np.nan])), "invalid"),
            (shot(0.01, generation=(1, 1, 0)), "generation"),
            (shot(0.01, HOME + [0.03, 0.0]), "lost"),
            (shot(0.01, points=()), "lost"),
            (shot(0.01, points=(HOME, HOME + [0.0, 0.065])), "ambiguous"),
        ]
        for bad, why in cases:
            with self.subTest(why=why):
                run = Pickup(HOME, GEN)
                run.tick(0.0, STILL, shot(0.0), clear)
                self.assertIsNone(run.tick(0.01, STILL, bad, clear))
                self.assertEqual(run.reason, why)
                self.assertIsNone(run.tick(0.02, STILL, shot(0.02), clear))
                self.assertEqual(run.reason, why)

    def test_clearance_and_identity_are_checked_during_descent(self):
        for arm, why in [
            (replace(STILL, clearance=0.004), "clearance"),
            (replace(STILL, stopped=False), "interlock"),
            (replace(STILL, generation=(9, 1, 3)), "generation"),
            (replace(STILL, velocity=np.array([0.026, 0.0])), "rel_speed"),
            (replace(STILL, permitted=False), "interlock"),
        ]:
            run = Pickup(HOME, GEN)
            for i in range(51):
                ref = run.tick(i / 100, STILL, shot(i / 100) if i % 5 == 0 else None, clear)
                if ref and i < 45:
                    self.assertGreater(ref.gap, 0)
            self.assertEqual(run.phase, "descend")
            self.assertIsNone(run.tick(0.51, arm, None, clear))
            self.assertEqual((run.phase, run.reason), ("stop", why))
            self.assertIsNone(run.tick(0.52, STILL, shot(0.52), clear))

    def test_no_early_lift_or_false_success_from_static_colour(self):
        run = Pickup(HOME, GEN)
        for i in range(96):
            t = i / 100
            gap = 0.075 if i < 55 else 0.0 if i < 80 else 0.026
            frame = shot(t, gap=gap, raised=i < 80) if i % 5 == 0 else None
            run.tick(t, replace(STILL, gap=gap), frame, clear)
        self.assertEqual(run.reason, "empty")
        self.assertNotIn("lift", {p: t for t, p in run.events})
        events = {p: t for t, p in run.events}
        self.assertGreaterEqual(events["probe"] - events["seat"], 0.20 - 1e-9)

    def test_measured_miss_cannot_hide_behind_a_smooth_prediction(self):
        run = Pickup(HOME, GEN)
        for i in range(51):
            run.tick(i / 100, STILL, shot(i / 100) if not i % 5 else None, clear)
        self.assertEqual(run.phase, "descend")
        # The arm was off at exposure but is back on target by delivery.
        self.assertIsNone(run.tick(0.51, STILL, shot(0.505, tip_xy=HOME + [0.006, 0.0]), clear))
        self.assertEqual(run.reason, "image_error")

    def test_one_new_raised_frame_is_not_three(self):
        run = Pickup(HOME, GEN)
        for i in range(95):
            t = i / 100
            gap = 0.075 if i < 55 else 0.0 if i < 80 else 0.026
            frame = shot(t, gap=gap, raised=True) if i <= 80 and i % 5 == 0 else None
            run.tick(t, replace(STILL, gap=gap), frame, clear)
        self.assertEqual(run.reason, "stale")
        self.assertNotIn("lift", [p for _, p in run.events])

    def test_contact_cannot_be_inferred_from_the_truth_model(self):
        sphere = Sphere(NOMINAL, HOME, None)
        # Actual mismatch makes attachment impossible despite an arm command.
        tip = np.array([*HOME, 0.0325])
        sphere.seat(0.5, [(0.006, 0.0, 0.0)] * 21, tip, tip)
        self.assertFalse(sphere.attached)
        sphere.seat(0.5, [(0.0, 0.026, 0.0)] * 21, tip, tip)
        self.assertFalse(sphere.attached)


class ArcEvidence(unittest.TestCase):
    axes = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])

    def observe(self, image, gap, **kw):
        return measure(
            image,
            "red",
            np.array([-0.06425, 0.0, 0.1675 + gap]),
            self.axes,
            np.array([0.0, 0.0, 0.0325 + gap]),
            **kw,
        )

    def test_only_a_tracked_edge_can_be_used_near_contact(self):
        image = picture((0.0, -0.06425), 0.1675, 205)
        floor, raised = self.observe(image, 0.0, tracked=True)
        self.assertEqual(len(floor), 1)
        np.testing.assert_allclose(floor[0], [0.0, 0.0], atol=0.0006)
        self.assertFalse(raised)
        self.assertTrue(self.observe(image, 0.026, tracked=True)[1])
        self.assertFalse(self.observe(image, 0.008, tracked=True)[1])

    def test_floor_left_behind_or_wrong_colour_is_not_held(self):
        image = picture((0.0, -0.06425), 0.1935, 205)
        floor, raised = self.observe(image, 0.026, tracked=True)
        self.assertEqual(len(floor), 1)
        self.assertFalse(raised)
        self.assertEqual(self.observe(image[:, :, ::-1], 0.026, tracked=True), ([], False))
        image[:] = (10, 120, 110)
        image[199:223, 540:870] = (220, 15, 15)
        self.assertEqual(self.observe(image, 0.026, tracked=True), ([], False))


class LinkedSimulation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        build = Path(cls.tmp.name)
        library = os.environ.get("UPPER_ARM_PATH")
        if library is None:
            subprocess.run(
                ["cmake", "-S", str(HERE), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release"],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            subprocess.run(
                ["cmake", "--build", str(build), "--target", "upper_arm_path"],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            library = build / "libupper_arm_path.so"
        cls.robot = Robot(Path(library))
        cls.factory = partial(ServoArm, core=CServoCore(build))

    def test_bracketed_moving_base_and_arm(self):
        # Same pose at the exposure, deliberately different at delivery.
        arm = Arm(self.robot, 0.25, 0.075)
        image = picture((0.0, -0.06425), 0.2425, 205)
        history = [Odom(t, GEN, Pose(*(DOCK + [x, 0.0, x * 3.0]))) for t, x in [(0.0, -0.003), (0.01, 0.003)]]
        joints = [(0.0, GEN, arm.q - [0.005, 0.001, 0.004]), (0.01, GEN, arm.q + [0.005, 0.001, 0.004])]

        def exposure(t=0.005, js=joints):
            return camera_exposure(self.robot, image, "red", t, history, js, GEN)

        result = exposure()
        self.assertEqual(len(result.points), 1)
        np.testing.assert_allclose(result.points[0], arm.tip[:2], atol=0.0006)
        self.assertFalse(exposure(0.02).points)
        self.assertFalse(exposure(js=[(0.0, (0, 1, 0), arm.q), joints[1]]).points)
        self.assertFalse(exposure(js=[joints[0], (0.5, GEN, arm.q)]).points)
        history[-1] = Odom(0.01, (0, 1, 0), history[-1].pose)
        self.assertFalse(exposure().points)

    def run_case(self, **changes):
        return trial(self.robot, replace(NOMINAL, **changes), arm_type=self.factory)

    def test_relative_speed_and_position_through_dwell(self):
        for vx in (0, 20, 30, 40):
            row = self.run_case(vx=vx)
            self.assertTrue(row["success"], row)
            self.assertLessEqual(row["dwell_mm"], 5.0)
            self.assertLessEqual(row["dwell_mm_s"], 25.0)
            self.assertAlmostEqual(row["speed_mm_s"], vx)
            if vx:
                self.assertLess(row["predicted_mm"], row["last_mm"])
        self.assertEqual(self.run_case(vx=50)["phase"], "skip")
        self.assertFalse(self.run_case(vx=30, slow=True)["success"])

    def test_long_descent_requires_a_longer_baseline_not_older_images(self):
        capped = self.run_case(vx=20, slow=True)
        self.assertTrue(capped["success"])
        self.assertGreaterEqual(capped["descent_s"], 0.60)
        self.assertEqual(self.run_case(vx=20, vy=2, slow=True)["reason"], "lateral")
        self.assertEqual(self.run_case(vx=20, latency=0.08, slow=True)["reason"], "stale")
        for fault in ("crossing", "brake", "empty", "drop"):
            row = self.run_case(vx=20, slow=True, fault=fault)
            self.assertFalse(row["success"], row)

    def test_stopped_ball_terminates_before_contact(self):
        for slow, vx in ((True, 20), (False, 25), (False, 30), (False, 40)):
            row = self.run_case(fault="brake", vx=vx, slow=slow)
            self.assertEqual(row["reason"], "overrun", row)
            self.assertIsNone(row["contact_s"])
            self.assertLess(row["descent_max_mm"], 5)

    def test_loss_and_ambiguity(self):
        for fault, why in [
            ("crossing", "ambiguous"),
            ("pair", "ambiguous"),
            ("occlusion", "lost"),
            ("other_color", "lost"),
            ("empty", "empty"),
            ("drop", "dropped"),
            ("reset", "generation"),
            ("wall", "clearance"),
            ("moving", "interlock"),
        ]:
            with self.subTest(fault=fault):
                row = self.run_case(fault=fault)
                self.assertEqual(row["reason"], why)
                self.assertFalse(row["success"])
        self.assertTrue(self.run_case(vx=20, vy=20, fixed=False, radius=0.235)["success"])
        self.assertFalse(self.run_case(vx=20, vy=20)["success"])
        self.assertFalse(self.run_case(fault="brake")["success"])
        self.assertEqual(self.run_case(latency=0.08)["reason"], "stale")


if __name__ == "__main__":
    unittest.main()
