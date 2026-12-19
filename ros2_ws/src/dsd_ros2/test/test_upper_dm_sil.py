"""OB operation with the upper body on its own USB-CAN link (upper_dm node), lockstep SIL.

Central V3 SIL drives the base only (forward_upper_goal=false); the upper_dm node talks to a
simulated 6e8ee084 (tools.upper_dm.test_controller.FakeUpper) instead of the DM adapter.
"""

import os
import sys
import unittest
from unittest.mock import patch

from dsd_ros2 import teleop_node as teleop
from dsd_ros2 import upper_dm_node
from dsd_ros2.central_bridge_node import CentralBridge
from rclpy.parameter import Parameter

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import test_ob_demo_sil as base  # noqa: E402
from test_ob_demo_sil import READY, RUNNING, E  # noqa: E402

from tools.upper_dm.test_controller import FakeUpper  # noqa: E402


class UpperDmSil(base.ObDemoSil):
    def setUp(self):
        self.fake = FakeUpper()
        self.phases = []
        self.enterContext(patch.object(upper_dm_node, "J301", lambda *args, **kwargs: _Bus()))
        self.enterContext(patch.object(upper_dm_node, "load_uid", lambda d: bytes(range(1, 13))))
        self.enterContext(patch.object(upper_dm_node, "UpperClient", lambda bus, uid: self.fake))
        orig_bridge, orig_teleop = CentralBridge.__init__, teleop.Teleop.__init__

        def bridge_init(node, **kw):
            orig_bridge(
                node,
                parameter_overrides=[
                    Parameter("stepped", value=True),
                    Parameter("forward_upper_goal", value=False),
                    Parameter("ob_mode", value="manual"),
                ],
            )
            node.ob_ready = True  # simulated preflight passed; still requires a new Options edge

        def teleop_init(node, **kw):
            orig_teleop(node, parameter_overrides=[Parameter("require_upper_drive_ok", value=True)])

        self.enterContext(patch.object(CentralBridge, "__init__", bridge_init))
        self.enterContext(patch.object(teleop.Teleop, "__init__", teleop_init))
        super().setUp()
        self.enterContext(patch.object(upper_dm_node.time, "monotonic", lambda: self.clock.ns / 1e9))
        self.upper_node = upper_dm_node.UpperDm()
        self.upper_node.timer.cancel()
        self.upper_node.get_clock = lambda: self.clock
        self.addCleanup(self.upper_node.destroy_node)
        self.executor.add_node(self.upper_node)
        self.until(
            lambda: all(
                p.get_subscription_count()
                for p in (
                    self.teleop.goal,
                    self.upper_node.drive_ok,
                    self.upper_node.joints,
                    self.bridge.state,
                )
            )
        )

    def wired(self):
        return (self.bridge.odom, self.bridge.state, self.teleop.pad, self.teleop.mode)

    def step(self, seconds, poll=True, homing=False):
        for _ in range(round(seconds / 0.01)):
            if self.ticks % 2 == 0:
                if poll:
                    self.teleop.poll()
                self.drain()
                self.upper_node.tick()
                st = self.upper_node.ctl.st
                phase = (
                    upper_dm_node.HOMING_STEPS[self.upper_node.ctl.homing_step]
                    if st.state == "homing"
                    else st.state
                )
                if not self.phases or self.phases[-1] != phase:
                    self.phases.append(phase)
                    if os.environ.get("DSD_OB_TRACE"):
                        from tools.ob_demo import PHASES, UPPER

                        print(
                            f"SIL  {self.ticks / 100:5.2f} s   上半身 {PHASES.get(phase, UPPER.get(phase, phase))}",
                            flush=True,
                        )
                self.drain()
            n = len(self.odom)
            self.bridge.synchronize()
            self.until(lambda n=n: len(self.odom) > n, "odom")
            self.drain()
            self.ticks += 1

    def test_ob_sequence(self):  # replaces the central-upper sequence of the base class
        self.press()
        self.step(0.2)
        self.press(E.BTN_START)
        self.step(0.04)
        self.press()
        self.step(1.0)
        self.assertEqual(self.state()[0], READY)
        self.assertEqual(self.upper_node.ctl.st.state, "settling")
        x0 = self.x()
        self.press(E.BTN_TR)
        self.step(0.1)
        self.press(E.BTN_TR, ABS_Y=0)
        self.step(0.5)
        self.assertAlmostEqual(self.x(), x0, places=3)  # no driving before the upper is enabled
        self.press()
        self.step(3.5)  # 4 s supply settle, then enable while stopped in Ready
        self.assertEqual(self.upper_node.ctl.st.state, "idle")

        # L1 + triangle held: homing (12/16 order), aborted if released.
        self.press(E.BTN_TL)
        self.step(0.1)
        self.press(E.BTN_TL, E.BTN_NORTH)
        for _ in range(40):
            self.step(0.5)
            if self.upper and self.upper[-1].homed:
                break
        self.assertTrue(self.upper[-1].homed)
        self.assertEqual(
            [p for p in self.phases if p in upper_dm_node.HOMING_STEPS],
            ["z_min", "z_max", "park_z", "r_min", "r_max"],
        )
        self.press(E.BTN_TL)
        self.step(0.1)
        self.press(E.BTN_TL, E.BTN_WEST)
        self.step(0.8)
        self.assertEqual(self.upper[-1].gripper_state, 2)
        self.press(E.BTN_TL)
        self.step(0.1)
        self.press(E.BTN_TL, E.BTN_WEST)
        self.step(0.6)
        self.assertEqual(self.upper[-1].gripper_state, 1)

        # Release triangle, keep L1: right stick retracts R (Z is parked high).
        r0 = self.upper[-1].r_m
        self.press(E.BTN_TL, ABS_RY=255)
        self.step(0.6)
        self.assertLess(self.upper[-1].r_m, r0 - 0.01)
        self.assertFalse(self.upper_node.ctl.st.drive_ok)

        # At low clearance, the held R target must not follow the Z stick down.
        z0 = self.fake.z
        self.press(E.BTN_TL, ABS_Y=255)
        self.step(0.4)
        self.assertGreaterEqual(self.fake.z, z0 - 5.1)
        self.assertTrue(self.upper_node.ctl.st.guard)

        # L1 released, R1 + stick at once: no drive until neutral and the upper reports drive_ok.
        x0 = self.x()
        self.press(E.BTN_TR, ABS_Y=0)
        self.step(0.3)
        self.assertAlmostEqual(self.x(), x0, places=3)
        self.press(E.BTN_TR)
        self.step(0.2)
        self.press(E.BTN_TR, ABS_Y=0)
        self.step(0.6)
        self.assertEqual(self.state()[0], RUNNING)
        if os.environ.get("DSD_OB_TRACE"):
            print("SIL  R1＋左スティック　走行、上半身保持", flush=True)
        self.assertGreater(self.x(), x0 + 0.02)
        self.assertEqual(self.upper_node.ctl.st.state, "hold")
        held = self.fake.r
        # L1 while driving: no upper motion (not still, not Ready).
        self.press(E.BTN_TL, ABS_RY=0)
        self.step(0.4)
        self.assertAlmostEqual(self.fake.r, held, places=3)

        # Circle: central stops, coil off -> upper driver state reset, origins lost.
        self.press(E.BTN_EAST)
        self.step(0.1)
        self.press()
        self.step(1.5)
        self.assertEqual(self.upper_node.ctl.st.state, "off")
        self.assertFalse(self.upper_node.ctl.st.homed)
        if os.environ.get("DSD_OB_TRACE"):
            print("SIL  ○　両系統停止、動力OFF", flush=True)


class _Bus:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


if __name__ == "__main__":
    unittest.main()
