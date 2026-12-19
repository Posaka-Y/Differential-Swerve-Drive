"""Upper-body USB-CAN controller against a simulated 6e8ee084 (no hardware)."""

import unittest

from tools.upper_dm.client import ACTIVE, TAG
from tools.upper_dm.controller import (FAULT, HOLD, HOMING, IDLE, MANUAL, OFF, SETTLING, Inputs,
                                       UpperController)

DT = 0.02
Z_LIM, R_LIM = (100.0, 460.0), (50.0, 420.0)  # MCU mm at the switches
Z_LO, R_LO = -156.0, -65.0


class FakeUpper:
    def __init__(self):
        self.z, self.r = 300.0, 200.0
        self.mode = {"z": 2, "r": 2}
        self.enabled = False
        self.state = ACTIVE
        self.calls = []
        self.s_us = 500
        self.z_sag = 0.0  # external load pulling Z down in velocity mode (mm/s)

    def ping(self):
        return TAG

    def inspect_idle(self):
        self.idle_seq=getattr(self,"idle_seq",0)+40
        return dict(tag=f"{TAG:08x}", uid_ok=True, ms=self.idle_seq, motor_rx=0,
                    limits=0, latency_ms=1.0)

    def enable(self):
        self.enabled = True

    def setup_steps(self):
        return iter(())

    def apply(self, axis, values):
        if "mode" in values:
            self.mode[axis] = values["mode"]

    def stop(self):
        self.calls.append("stop")
        return (3, 3, 3, 0, 0)

    def _axis(self, pos, cmd, mode, lim, sag=0.0):
        if mode == 2:
            v = cmd / 10.0 - sag
        else:
            err = cmd / 10.0 - pos
            v = max(-50.0, min(50.0, err / DT))
        new = min(max(pos + v * DT, lim[0]), lim[1])
        return new, (new - pos) / DT

    def rzs(self, z, r, close):
        self.calls.append(("rzs", round(z), round(r), close))
        self.z, zv = self._axis(self.z, z, self.mode["z"], Z_LIM, self.z_sag)
        self.r, rv = self._axis(self.r, r, self.mode["r"], R_LIM)
        zl = (1 if self.z <= Z_LIM[0] else 0) | (2 if self.z >= Z_LIM[1] else 0)
        rl = (1 if self.r <= R_LIM[0] else 0) | (2 if self.r >= R_LIM[1] else 0)
        target = 500 if close else 1600  # 25 us per 10 ms slew
        self.s_us += max(-50, min(50, target - self.s_us))
        return {"z_state": self.state, "r_state": ACTIVE, "s_state": ACTIVE, "z_lim": zl, "r_lim": rl,
                "s_us": self.s_us, "z_pos": self.z, "r_pos": self.r, "z_vel": zv, "r_vel": rv}


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.up = FakeUpper()
        self.c = UpperController(self.up, Z_LO, R_LO)
        self.t = 0.0

    def run_for(self, seconds, powered=True, ready=True, still=True, goal=None, link=True):
        st = None
        for _ in range(round(seconds / DT)):
            self.t += DT
            g = None if goal is None else dict(goal, t=self.t)
            st = self.c.step(Inputs(self.t, link, powered, ready, still, g))
        return st

    def home(self):
        self.run_for(4.2)
        st = self.run_for(30, goal={"home": 1, "z_fw": 0, "r_fw": 0, "grip": 0})
        self.assertTrue(st.homed)
        self.assertEqual(st.state, HOLD)
        return st

    def test_off_enable_idle(self):
        st = self.run_for(0.5, powered=False)
        self.assertEqual(st.state, OFF)
        self.assertTrue(st.drive_ok)
        st = self.run_for(1.0)
        self.assertEqual(st.state, SETTLING)
        self.assertFalse(st.drive_ok)  # powered but not enabled yet: no driving
        st = self.run_for(3.2, ready=False)
        self.assertEqual(st.state, SETTLING)  # enables only while stopped in Ready
        st = self.run_for(0.2)
        self.assertEqual(st.state, IDLE)
        self.assertTrue(self.up.enabled and st.drive_ok)
        self.assertFalse(st.homed)

    def test_homing_order_and_park(self):
        st = self.home()
        # Finish at R extension, with Z held 25 mm below the upper switch.
        self.assertAlmostEqual(self.up.z, Z_LIM[1] - 25, delta=3)
        self.assertAlmostEqual(self.up.r, R_LIM[1], delta=3.5)
        self.assertAlmostEqual(st.z_fw, Z_LO + (Z_LIM[1] - 25 - Z_LIM[0]), delta=3)
        st = self.run_for(0.3)
        self.assertTrue(st.drive_ok)

    def test_homing_needs_continuous_request(self):
        self.run_for(4.2)
        self.run_for(0.2, goal={"home": 1, "z_fw": 0, "r_fw": 0, "grip": 0})
        st = self.run_for(0.2)  # released
        self.assertEqual(st.state, IDLE)
        self.assertFalse(st.homed)
        st = self.run_for(0.2, ready=False, goal={"home": 1, "z_fw": 0, "r_fw": 0, "grip": 0})
        self.assertEqual(st.state, IDLE)  # driving: no homing

    def test_manual_hold_and_drive_ok(self):
        st = self.home()
        z0 = st.z_fw
        goal = {"home": 0, "z_fw": z0 - 40, "r_fw": st.r_fw, "grip": 0}
        st = self.run_for(0.4, goal=goal)
        self.assertEqual(st.state, MANUAL)
        self.assertFalse(st.drive_ok)
        st = self.run_for(0.04, goal=dict(goal, grip=2))  # square pressed just before L1 release
        st = self.run_for(0.08)  # goal stops: hold within 60 ms, drive only after the gripper and 100 ms still
        self.assertEqual(st.state, HOLD)
        self.assertFalse(st.drive_ok)
        st = self.run_for(0.3)
        self.assertFalse(st.drive_ok)  # gripper still travelling (1100 us at 25 us/10 ms)
        st = self.run_for(0.4)
        self.assertTrue(st.drive_ok)
        self.assertEqual(st.grip, 2)
        z_hold = self.up.z
        st = self.run_for(0.5, ready=False, goal=dict(goal, z_fw=z0 - 100))
        self.assertEqual(st.state, HOLD)  # base driving / not Ready: goal ignored
        self.assertAlmostEqual(self.up.z, z_hold, places=3)

    def test_z_r_clearance(self):
        st = self.home()
        # R is extended: Z may not go below the clearance height.
        st = self.run_for(3, goal={"home": 0, "z_fw": Z_LO + 10, "r_fw": st.r_fw, "grip": 0})
        self.assertTrue(st.guard)
        self.assertGreater(self.up.z, Z_LIM[1] - 25 - 3)
        # Stow R, then Z may go down; R may not extend while Z is low.
        st = self.run_for(8, goal={"home": 0, "z_fw": st.z_fw, "r_fw": R_LO, "grip": 0})
        st = self.run_for(8, goal={"home": 0, "z_fw": Z_LO + 10, "r_fw": R_LO, "grip": 0})
        self.assertLess(self.up.z, Z_LIM[0] + 15)
        r = self.up.r
        st = self.run_for(1, goal={"home": 0, "z_fw": st.z_fw, "r_fw": R_LO + 150, "grip": 0})
        self.assertTrue(st.guard)
        self.assertAlmostEqual(self.up.r, r, places=3)

    def test_power_loss_and_fault(self):
        self.home()
        st = self.run_for(0.1, powered=False)
        self.assertEqual(st.state, OFF)
        self.assertFalse(st.homed)
        self.run_for(4.2)
        self.up.state = 4  # ABORTED
        st = self.run_for(0.1)
        self.assertEqual(st.state, FAULT)
        self.assertFalse(st.drive_ok)
        self.assertIn("stop", self.up.calls)


if __name__ == "__main__":
    unittest.main()


class SafetyTest(ControllerTest):
    def test_setup_does_not_enable_after_permission_is_lost(self):
        self.up.setup_steps = lambda: iter(range(50))
        self.run_for(4.12)
        self.assertFalse(self.up.enabled)
        self.run_for(0.5, ready=False)
        self.assertFalse(self.up.enabled)
        self.run_for(0.1)
        self.assertFalse(self.up.enabled)
        self.run_for(0.5)
        self.assertTrue(self.up.enabled)

    def test_r_waits_for_high_z_and_stops_on_sag(self):
        self.run_for(4.2)
        self.assertTrue(self.up.enabled)
        home = {"home": 1, "grip": 0, "z_fw": 0, "r_fw": 0}
        initial_r = self.up.r
        for _ in range(700):
            st = self.run_for(DT, goal=home)
            if self.c.homing_step == 3:
                break
            self.assertEqual(self.up.r, initial_r)
        self.assertEqual(self.c.homing_step, 3)
        self.assertAlmostEqual(self.up.z, Z_LIM[1]-25, delta=2.5)
        st.tel["z_pos"] -= 15
        self.assertEqual(self.run_for(DT,goal=home).state, FAULT)
        self.assertEqual(self.up.r, initial_r)

    def test_opposing_switches_fault(self):
        self.run_for(4.2)
        original = self.up.rzs
        self.up.rzs = lambda *args: dict(original(*args), z_lim=3)
        self.assertEqual(self.run_for(DT).state, FAULT)

    def test_missing_rzs_reply(self):
        st = self.home()
        origin = self.c.z_min, self.c.r_min
        exchange = self.up.rzs
        self.up.rzs = lambda *_: (_ for _ in ()).throw(TimeoutError())
        self.assertTrue(self.run_for(DT).homed)
        self.assertEqual(self.c.rzs.failures, 1)
        self.up.rzs = exchange
        self.assertEqual(self.run_for(DT).state, HOLD)
        self.assertEqual((self.c.z_min, self.c.r_min), origin)
        self.up.rzs = lambda *_: (_ for _ in ()).throw(TimeoutError())
        self.assertFalse(self.run_for(.08).drive_ok)
        self.assertEqual(self.run_for(.06).state, FAULT)
        self.assertFalse(st.homed)

    def test_link_loss_keeps_fault_and_blocks_drive(self):
        self.run_for(4.2)
        self.up.state = 4
        st = self.run_for(0.1)
        self.assertEqual(st.state, FAULT)
        self.up.state = ACTIVE
        st = self.run_for(0.5, link=False, powered=False)  # state unknown, not "coil off"
        self.assertEqual(st.state, FAULT)
        self.assertFalse(st.drive_ok)
        st = self.run_for(0.1)  # link back, still powered: still FAULT, no re-enable
        self.assertEqual(st.state, FAULT)
        st = self.run_for(0.1, powered=False)  # fresh coil-off report clears it
        self.assertEqual(st.state, OFF)
        self.assertTrue(st.drive_ok)

    def test_link_loss_stops_motion(self):
        st = self.home()
        goal = {"home": 0, "z_fw": st.z_fw - 50, "r_fw": st.r_fw, "grip": 0}
        self.run_for(0.2, goal=goal)
        st = self.run_for(0.1, link=False, goal=goal)
        self.assertEqual(st.state, HOLD)
        self.assertFalse(st.drive_ok)

    def test_homing_holds_z_while_r_moves(self):
        self.run_for(4.2)
        modes = []
        for _ in range(1500):
            self.t += DT
            st = self.c.step(Inputs(self.t, link_ok=True, powered=True, ready=True, base_still=True,
                                    goal={"t": self.t, "home": 1, "z_fw": 0, "r_fw": 0, "grip": 0}))
            if st.state == HOMING and self.c.homing_step >= 3:
                if self.up.z_sag:  # from the first R step on (after the step that parked Z)
                    modes.append(self.up.mode["z"])
                self.up.z_sag = 30.0  # a load pulls Z down; velocity mode would let it sink
            if st.state != HOMING:
                break
        self.assertTrue(st.homed, st.error)
        self.assertEqual(set(modes), {3})  # Z in position mode during R min / R max

    def test_goal_expires_after_60ms(self):
        st = self.home()
        goal = {"home": 0, "z_fw": st.z_fw - 30, "r_fw": st.r_fw, "grip": 0}
        self.run_for(0.2, goal=goal)
        self.t += 0.08  # teleop stopped sending (L1 released)
        st = self.c.step(Inputs(self.t, link_ok=True, powered=True, ready=True, base_still=True,
                                goal=dict(goal, t=self.t - 0.08)))
        self.assertEqual(st.state, HOLD)

    def test_stuck_switch_faults(self):
        self.run_for(4.2)
        global Z_LIM
        st = None
        old = Z_LIM
        try:
            Z_LIM = (200.0, 460.0)  # lower switch triggers early: 260 mm stroke
            st = self.run_for(30, goal={"home": 1, "z_fw": 0, "r_fw": 0, "grip": 0})
        finally:
            Z_LIM = old
        self.assertEqual(st.state, FAULT)
        self.assertIn("stroke", st.error)


class ObservationTest(unittest.TestCase):
    def test_all_limit_bit_permutations(self):
        from tools.upper_dm.client import limit_flags
        self.assertEqual([limit_flags(1, 0),limit_flags(2, 0),limit_flags(0, 1),limit_flags(0, 2)],
                         [4, 1, 2, 8])
        self.assertEqual({limit_flags(z,r) for z in range(4) for r in range(4)}, set(range(16)))

    def test_read_only_probe_checks_identity_and_contacts(self):
        import struct
        from unittest.mock import Mock
        from tools.upper_dm.client import UpperClient
        uid=bytes(range(12))
        client=UpperClient(Mock(fragments=Mock(reordered=0)),uid)
        replies={b"PING": (TAG,42,*struct.unpack("<3I",uid)), b"STAT": (43,0,0,0,0x180000),
                 b"ZSTA": (2<<16,0,0,0,0), b"RSTA": (1<<16,0,0,0,0)}
        client.ask=Mock(side_effect=lambda op,**kw:replies[op])
        status=client.inspect_idle()
        self.assertEqual(status["limits"],3)
        self.assertEqual([c.args[0] for c in client.ask.call_args_list], list(replies))
        replies[b"RSTA"]=(2,0,0,0,0)
        with self.assertRaisesRegex(RuntimeError,"not idle"):client.inspect_idle()
        replies[b"PING"]=(TAG,42,1,2,3)
        with self.assertRaisesRegex(RuntimeError,"UID"):client.inspect_idle()

    def test_j301_observation_rejects_all_outputs(self):
        from tools.upper_dm.link import REQUEST
        from tools.upper_dm.transport import J301
        t=J301.__new__(J301)
        t.uid,t.control=bytes(range(12)),False
        for op in (b"ZENA",b"RENA",b"SENA",b"STOP",b"ZPAR",b"RZS1",b"RZS0",b"BOOT"):
            with self.subTest(op=op),self.assertRaisesRegex(ValueError,"read-only"):
                t.send(REQUEST.pack(op,1,0,t.uid+b"RZ01",b"UPD1"))
