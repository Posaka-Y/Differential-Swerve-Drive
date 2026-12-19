import unittest

from tools.tape_cycle import DISTANCE, LEG, SPEED, Plan, profile


class TestCycle(unittest.TestCase):
    def test_profile(self):
        self.assertAlmostEqual(profile(LEG)[0], DISTANCE)
        self.assertAlmostEqual(
            sum(profile(i * 0.001)[1] * 0.001 for i in range(10000)), 0.8, places=6
        )

    def test_cycle(self):
        plan = Plan()
        x = 0.0
        v = 0.0
        for i in range(1600):
            v = plan.update(i * 0.02, [0, x, 0, 0, v, 0, 0], [v * 30 / SPEED] * 3)
            self.assertLessEqual(abs(v), SPEED)
            x += 0.02 * v
            if plan.done:
                break
        self.assertTrue(plan.done)
        self.assertAlmostEqual(x, 0.0, places=3)
        self.assertEqual(list(plan.windows), ["start", "turn", "home"])
        self.assertEqual(v, 0.0)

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
        self.x = self.v = 0.0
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
                3 if self.v else 2 * power,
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
                self.v = 0.0
            if p.type == w.TELEOP_INPUT:
                _, _, flags, v, _, _ = w.LAYOUT[p.type].unpack(p.payload)
                if flags & w.OPTIONS:
                    self.presses += 1
                    self.ready = True
                    self.epoch = 1
                if v:
                    assert self.ready and flags & w.R1
                    self.demand.append(v)
                self.v = v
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
                self.assertAlmostEqual(p.x, 0.0, places=3)
                self.assertLess(min(p.demand), 0)
            else:
                self.assertIn("R1", result["error"])
                self.assertGreater(min(p.demand), 0)

    def test_closed(self):
        self.simulate(90)

    def test_release_during_outbound(self):
        self.simulate(10)
