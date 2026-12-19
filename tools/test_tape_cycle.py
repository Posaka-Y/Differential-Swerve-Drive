import math
import unittest

from tools.tape_cycle import DISTANCE, LEG, SPEED, Plan, profile


class TestCycle(unittest.TestCase):
    def test_profile(self):
        self.assertAlmostEqual(profile(LEG)[0], DISTANCE)
        self.assertAlmostEqual(
            sum(profile(i * 0.001)[1] * 0.001 for i in range(10000)), 0.8, places=6
        )

    def run_cycle(self, delay=0, coast=0.15, noise=0, yaw=0, tolerance=0.005):
        plan = Plan()
        x = v = 0.0
        angle = math.radians(yaw)
        for i in range(1800):
            t = i * 0.02
            moving = plan.phase in ("out", "back")
            heading = 0 if plan.phase == "start" else angle
            measured = v + (-1) ** i * noise if moving else v
            cmd = plan.update(
                t, [0, x, 0, heading, measured, 0, 0], [v * 30 / SPEED] * 3
            )
            self.assertLessEqual(abs(cmd), SPEED)
            if plan.phase in ("out", "back"):
                self.assertGreaterEqual(cmd if plan.phase == "out" else -cmd, 0)
                if t - plan.since < delay:
                    cmd = 0
            else:
                self.assertEqual(cmd, 0)
            if plan.phase == "back" and plan.since == t:
                self.assertAlmostEqual(x, DISTANCE, delta=tolerance)
            x += 0.02 * v * math.cos(heading)
            v += (cmd - v) * 0.02 / coast
            if plan.done:
                break
        self.assertTrue(plan.done)
        self.assertEqual(list(plan.windows), ["start", "turn", "home"])
        self.assertEqual(list(plan.leg_stops), ["out", "back"])
        for stop in plan.leg_stops.values():
            self.assertFalse(stop["timeout"])
        self.assertAlmostEqual(x, 0, delta=tolerance)

    def test_cycle(self):
        self.run_cycle(tolerance=0.003)

    def test_variations(self):
        for case in (
            {"delay": 0.5},
            {"delay": 1.0},
            {"coast": 0.10},
            {"coast": 0.20},
            {"noise": 0.005},
            {"noise": -0.005},
            {"yaw": 3},
            {"yaw": -3},
        ):
            with self.subTest(**case):
                self.run_cycle(**case)

    def test_approach_speed_range(self):
        from unittest.mock import patch

        from tools import tape_cycle as tc

        for rpm in (10, 14, *range(15, 61)):
            speed = SPEED * rpm / 30
            ramp = speed / tc.ACCEL
            leg = DISTANCE / speed + ramp
            with self.subTest(rpm=rpm), patch.multiple(
                tc, SPEED=speed, RAMP=ramp, LEG=leg
            ):
                for phase, sign in (("out", 1), ("back", -1)):
                    plan = Plan()
                    plan.origin = [0] * 7
                    plan.phase, plan.since = phase, 0
                    goal = DISTANCE if sign == 1 else 0
                    for i, remaining in enumerate((0.03, 0.01, 0.0)):
                        pose = [0, goal - sign * remaining, 0, 0, 0, 0, 0]
                        cmd = sign * plan.update(leg + i * 0.02, pose, [0] * 3)
                        expected = (0.075, 0.05, 0)[i]
                        self.assertAlmostEqual(cmd, min(speed, expected))
                    self.assertFalse(plan.leg_stops[phase]["timeout"])

    def test_timeout(self):
        for remaining in (0.02, 0.051):
            plan = Plan()
            plan.origin = [0] * 7
            plan.phase, plan.since = "out", 0
            pose = [0, DISTANCE - remaining, 0, 0, 0, 0, 0]
            for i in range(121):
                t = LEG - 0.4 + i * 0.02
                cmd = plan.update(t, pose, [0] * 3)
                if i < 120:
                    self.assertGreater(cmd, 0)
            self.assertEqual(cmd, 0)
            self.assertTrue(plan.leg_stops["out"]["timeout"])
            self.assertEqual(plan.phase, "turn")
            for i in range(1, 150):
                self.assertEqual(plan.update(t + i * 0.02, pose, [0] * 3), 0)
            if remaining > 0.05:
                with self.assertRaisesRegex(RuntimeError, "50 mm"):
                    plan.update(t + 3.01, pose, [0] * 3)
            else:
                plan.update(t + 3.01, pose, [0] * 3)
                self.assertEqual(plan.phase, "back")

    def test_timeout_still_deadline(self):
        plan = Plan()
        plan.origin = [0] * 7
        plan.phase, plan.since = "back", 0
        pose = [0, 0.02, 0, 0, -0.02, 0, 0]
        for i in range(76):
            self.assertEqual(plan.update(LEG + 2 + i * 0.02, pose, [0] * 3), 0)
        with self.assertRaisesRegex(RuntimeError, "静止"):
            plan.update(LEG + 3.52, pose, [0] * 3)

    def test_stop_latched(self):
        for remaining in (-0.001, 0.004):
            plan = Plan()
            plan.origin = [0] * 7
            plan.phase, plan.since = "out", 0
            pose = [0, DISTANCE - remaining, 0, math.radians(3), 0.03, -0.01, 0]
            self.assertEqual(plan.update(LEG, pose, [0] * 3), 0)
            self.assertAlmostEqual(
                plan.leg_stops["out"]["vx_m_s"],
                0.03 * math.cos(pose[3]) + 0.01 * math.sin(pose[3]),
            )
            self.assertEqual(
                plan.update(LEG + 0.02, [0, 0.795, 0, 0, 0, 0, 0], [0] * 3), 0
            )
            self.assertEqual(plan.phase, "turn")

    def test_blocked(self):
        plan = Plan()
        with self.assertRaisesRegex(RuntimeError, "150 mm"):
            for i in range(400):
                plan.update(i * 0.02, [0] * 7, [0] * 3)

    def test_stale(self):
        plan = Plan()
        plan.update(0, [0] * 7, [0] * 3)
        with self.assertRaises(RuntimeError):
            plan.update(0.15, [0] * 7, [0] * 3)


class SimulatedPort:
    """Replay wheel/pose frames from the requested speed, without a serial device."""

    def __init__(self):
        self.t = 0.0
        self.x = self.v = self.cmd = 0.0
        self.boot = 24
        self.epoch = 0
        self.ready = False
        self.off = False
        self.ack = b""
        self.presses = 0
        self.demand = []

    def read(self, n):
        from tools.constants.robot_constants import CONSTANTS_HASH
        from tools.link import dsd_link as w

        self.t += 0.005
        self.x += self.v * 0.005
        self.v += (self.cmd - self.v) * 0.005 / 0.15
        stamp = round(self.t * 1e6)

        def f(kind, *values):
            return w.encode(kind, 1, w.LAYOUT[kind].pack(*values))

        packet = self.ack
        self.ack = b""
        power = int(self.ready)
        return (
            packet
            + f(w.HELLO, 1, 123, CONSTANTS_HASH, self.boot, self.epoch)
            + f(w.PEER_DIAG, stamp, 1, 2, 3, 4, 11, 12, 13, 14, 15)
            + f(
                w.STATE_FAST,
                stamp,
                self.x,
                0,
                0,
                self.v,
                0,
                0,
                (3 if self.v else 2) * power,
                0,
                power,
                0,
                0,
            )
            + f(
                w.DRIVE_STATE,
                stamp,
                0,
                0,
                0,
                *([self.v / SPEED * 30] * 3),
                *([0] * 6),
                *([63 if power else 36] * 3),
                *([0] * 10),
            )
            + f(w.IMU_ODOM_RAW, stamp, *([0] * 12), 5)
        )

    def write(self, packet):
        from tools.link import dsd_link as w

        for p in w.Decoder().feed(packet):
            if p.type == w.POLARITY_SET:
                self.ack = w.encode(w.POLARITY_ACK, 1, p.payload)
            if p.type == w.MODE_REQ:
                self.ready = False
                self.off = True
                self.cmd = 0.0
            if p.type == w.TELEOP_INPUT:
                _, _, flags, v, _, _ = w.LAYOUT[p.type].unpack(p.payload)
                if flags & w.OPTIONS:
                    self.presses += 1
                    self.ready = True
                    self.epoch = 1
                if v:
                    assert self.ready and flags & w.R1
                    self.demand.append(v)
                self.cmd = v
        return len(packet)


class CycleSession(unittest.TestCase):
    def simulate(self, release):
        import contextlib
        import sys
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        from tools import tape_cycle as tc

        p = SimulatedPort()
        pushed = False

        def controls(device):
            nonlocal pushed
            opt = p.t > 4 and not pushed
            pushed |= opt
            return opt, p.t > 5 and p.t < release, False, (0.0, 0.0, 0.0)

        with tempfile.TemporaryDirectory() as d, contextlib.ExitStack() as stack:
            stack.enter_context(
                patch.dict(
                    sys.modules,
                    serial=SimpleNamespace(
                        Serial=lambda *a, **k: contextlib.nullcontext(p)
                    ),
                )
            )
            stack.enter_context(
                patch.object(
                    tc,
                    "time",
                    SimpleNamespace(monotonic=lambda: p.t, sleep=lambda _: None),
                )
            )
            stack.enter_context(patch.object(tc, "controls", controls))
            stack.enter_context(patch.object(tc, "find_dualsense", return_value=Mock()))
            stack.enter_context(patch.object(tc, "load_cache", return_value=[1]))
            stack.enter_context(
                patch("tools.dev_polarity.old.load_cache", return_value=[1])
            )
            result = tc.execute(Path(d), lambda: None)
            self.assertEqual(p.presses, 1)
            self.assertTrue(p.off and result["off"])
            self.assertTrue(p.demand)
            self.assertLessEqual(max(map(abs, p.demand)), SPEED + 0.000001)
            self.assertEqual(result["completed"], release > 30)
            if result["completed"]:
                self.assertAlmostEqual(p.x, 0.0, delta=0.003)
                self.assertLess(min(p.demand), 0)
                self.assertEqual(list(result["leg_stops"]), ["out", "back"])
                return result["leg_stops"]["out"]["t"]
            else:
                self.assertIn("R1", result["error"])
                self.assertGreater(min(p.demand), 0)
                self.assertFalse(result["leg_stops"])

    def test_closed(self):
        self.simulate(90)

    def test_release_before_stop(self):
        self.simulate(self.simulate(90) - 0.02)

    def test_release_during_outbound(self):
        self.simulate(10)
