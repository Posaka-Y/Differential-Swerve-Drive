"""Offline operator, endpoint, and CAN trace acceptance boundaries."""

import contextlib
import io
import math
import unittest
from unittest.mock import Mock, patch

import numpy as np

from tools import ob_demo
from tools.link import dsd_link as link
from tools.low_speed import Operator
from tools.low_speed_can import COMMIT, STATE, Reversal
from tools.low_speed_ground import Pose, RoundTrip, Shadow, leg_speed


class ChassisTests(unittest.TestCase):
    def test_approval_is_not_interchangeable(self):
        for argv in (
            ["base-lift"],
            ["base-ground"],
            ["base-lift", "--base-authorized"],
            ["base-ground", "--base-authorized", "--can3", "can0"],
            ["base-ground", "--rotation-authorized"],
            ["manual", "--base-authorized"],
        ):
            with (
                self.subTest(argv=argv),
                patch.object(ob_demo, "operate") as run,
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                try:
                    ob_demo.main(argv)
                finally:
                    run.assert_not_called()

    def test_neutral_r1_limits_and_no_restart(self):
        op = Operator(Reversal(None, io.StringIO()))

        def sample(state, **kwargs):
            return op.step(0.0, state, None, True, **kwargs)

        with self.assertRaises(RuntimeError):
            sample(0, options=True)
        sample(0)
        self.assertEqual(sample(0, options=True)[3], link.ARM)
        self.assertEqual(sample(2)[3], link.RUN_TELEOP)
        with self.assertRaises(RuntimeError):
            sample(2, r1=True, forward=1)
        sample(2, r1=True)
        for sign in (1, -1):
            self.assertEqual(
                sample(3, r1=True, forward=sign, yaw=-sign)[1:3],
                (0.2 * sign, -0.5 * sign),
            )
        for bad in [
            {"r1": True, "forward": float("nan")},
            {"cancel": True},
            {},
            {"options": True},
        ]:
            with self.assertRaises(RuntimeError):
                sample(3, **bad)

    def test_speed_integral_and_stop_duration(self):
        self.assertAlmostEqual(sum(leg_speed(i * 0.005) for i in range(900)) * 0.005, 1.0)
        self.assertLessEqual(max(leg_speed(i * 0.005) for i in range(900)), 0.30)
        s = Mock()
        origin = Pose(0.0, 0.0, 0.0)
        turn = Pose(1.0, 0.0, 0.0)
        s.pose.side_effect = [origin, turn, origin]
        trip = RoundTrip(s)
        for k, pose in enumerate([origin, turn, origin]):
            t = k * 7.5
            self.assertEqual(trip.step(t, pose, True), 0.0)
            self.assertEqual(trip.step(t + 2.999, pose, True), 0.0)
            self.assertEqual(len(trip.stops), k)
            self.assertEqual(trip.step(t + 3, pose, True), 0.0)
            if k < 2:
                self.assertAlmostEqual(trip.step(t + 4, pose, False), (-1) ** k * 0.25)
        self.assertEqual(trip.report()["verdict"], "PASS")

    def test_missing_axis_stale_and_duplicate_rejected(self):
        s = Shadow(io.StringIO())
        for i in range(6):
            s.add(i * 0.05, np.zeros(1081), i * 0.05)
        with self.assertRaises(RuntimeError):
            s.pose()
        with self.assertRaises(RuntimeError):
            s.check(0.5)
        with self.assertRaises(RuntimeError):
            s.add(0.25, np.zeros(1081), 0.25)

    def test_invalid_turn_never_starts_reverse(self):
        for delta in (Pose(1.031, 0.0, 0.0), Pose(1.0, 0.0, math.radians(-2.01))):
            s = Mock()
            origin = Pose(0.0, 0.0, 0.0)
            s.pose.side_effect = [origin, delta]
            trip = RoundTrip(s)
            trip.step(0, origin, True)
            trip.step(3, origin, True)
            trip.step(7.5, delta, True)
            with self.assertRaises(RuntimeError):
                trip.step(10.5, delta, True)
            self.assertIsNone(trip.departed)
            self.assertEqual(trip.report()["verdict"], "FAIL")

    def test_can_missing_frames_and_incomplete_commit(self):
        audit = Reversal(None, io.StringIO())
        audit.session, audit.peers = (1, 1), (5, 6, 7)

        def sample(seq):
            audit.feed(0x2B1, STATE.pack(1, 1, 5, seq, 0, 5000 * seq, 0, 0, 0, 0, 0, 36, 1, 0))

        sample(1)
        with self.assertRaises(RuntimeError):
            sample(3)
        with self.assertRaises(RuntimeError):
            audit.feed(0x21, COMMIT.pack(1, 1, 1, 5000))

    def test_reversal_bounds_and_unobserved_wait(self):
        def target(angle, rpm):
            return (1, 1, 1, 5000, angle, 0, 0, rpm, 0, 0)

        for angle, rpm, actual in [
            (2701, -10000, 30000),
            (2700, -10001, 30000),
            (2700, -10000, 30001),
        ]:
            audit = Reversal(None, io.StringIO())
            audit.reverse.update(range(3))
            self.assertEqual(audit.report()["verdict"], "HOLD")
            audit.last = [target(0, 0)]
            audit.sign[0] = 1
            audit.waited.add(0)
            with self.assertRaises(RuntimeError):
                audit.evaluate(0, target(angle, rpm), [0] * 8 + [actual])
