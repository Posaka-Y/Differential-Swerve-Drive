"""Upper-body USB-CAN controller against a simulated 6e8ee084 (no hardware)."""

import unittest

from tools.upper_dm.client import ACTIVE, TAG
from tools.upper_dm.controller import FAULT, HOLD, IDLE, MANUAL, OFF, Inputs, UpperController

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

    def ping(self):
        return TAG

    def enable(self):
        self.enabled = True

    def apply(self, axis, values):
        if "mode" in values:
            self.mode[axis] = values["mode"]

    def stop(self):
        self.calls.append("stop")

    def _axis(self, pos, cmd, mode, lim):
        if mode == 2:
            v = cmd / 10.0
        else:
            err = cmd / 10.0 - pos
            v = max(-50.0, min(50.0, err / DT))
        new = min(max(pos + v * DT, lim[0]), lim[1])
        return new, (new - pos) / DT

    def rzs(self, z, r, close):
        self.calls.append(("rzs", round(z), round(r), close))
        self.z, zv = self._axis(self.z, z, self.mode["z"], Z_LIM)
        self.r, rv = self._axis(self.r, r, self.mode["r"], R_LIM)
        zl = (1 if self.z <= Z_LIM[0] else 0) | (2 if self.z >= Z_LIM[1] else 0)
        rl = (1 if self.r <= R_LIM[0] else 0) | (2 if self.r >= R_LIM[1] else 0)
        return {"z_state": self.state, "r_state": ACTIVE, "s_state": ACTIVE, "z_lim": zl, "r_lim": rl,
                "s_us": 500 if close else 1600, "z_pos": self.z, "r_pos": self.r, "z_vel": zv, "r_vel": rv}


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.up = FakeUpper()
        self.c = UpperController(self.up, Z_LO, R_LO)
        self.t = 0.0

    def run_for(self, seconds, powered=True, ready=True, still=True, goal=None):
        st = None
        for _ in range(round(seconds / DT)):
            self.t += DT
            g = None if goal is None else dict(goal, t=self.t)
            st = self.c.step(Inputs(self.t, powered, ready, still, g))
        return st

    def home(self):
        self.run_for(1.2)
        st = self.run_for(30, goal={"home": 1, "z_fw": 0, "r_fw": 0, "grip": 0})
        self.assertTrue(st.homed)
        self.assertEqual(st.state, HOLD)
        return st

    def test_off_enable_idle(self):
        st = self.run_for(0.5, powered=False)
        self.assertEqual(st.state, OFF)
        self.assertTrue(st.drive_ok)
        st = self.run_for(1.2)
        self.assertEqual(st.state, IDLE)
        self.assertTrue(self.up.enabled and st.drive_ok)
        self.assertFalse(st.homed)

    def test_homing_order_and_park(self):
        st = self.home()
        # Z max first, R min before Z min, then park: Z 25 mm below the top, R 20 mm out.
        self.assertAlmostEqual(self.up.z, Z_LIM[1] - 25, delta=3)
        self.assertAlmostEqual(self.up.r, R_LIM[0] + 20, delta=3.5)
        self.assertAlmostEqual(st.z_fw, Z_LO + (Z_LIM[1] - 25 - Z_LIM[0]), delta=3)
        st = self.run_for(0.3)
        self.assertTrue(st.drive_ok)

    def test_homing_needs_continuous_request(self):
        self.run_for(1.2)
        self.run_for(0.2, goal={"home": 1, "z_fw": 0, "r_fw": 0, "grip": 0})
        st = self.run_for(0.2)  # released
        self.assertEqual(st.state, IDLE)
        self.assertFalse(st.homed)
        st = self.run_for(0.2, ready=False, goal={"home": 1, "z_fw": 0, "r_fw": 0, "grip": 0})
        self.assertEqual(st.state, IDLE)  # driving: no homing

    def test_manual_hold_and_drive_ok(self):
        st = self.home()
        z0 = st.z_fw
        goal = {"home": 0, "z_fw": z0 - 40, "r_fw": st.r_fw, "grip": 2}
        st = self.run_for(0.4, goal=goal)
        self.assertEqual(st.state, MANUAL)
        self.assertFalse(st.drive_ok)
        self.assertEqual(st.grip, 2)
        st = self.run_for(0.02)  # goal stops: hold at once, drive only after 100 ms still
        self.assertEqual(st.state, HOLD)
        self.assertFalse(st.drive_ok)
        st = self.run_for(0.3)
        self.assertTrue(st.drive_ok)
        z_hold = self.up.z
        st = self.run_for(0.5, ready=False, goal=dict(goal, z_fw=z0 - 100))
        self.assertEqual(st.state, HOLD)  # base driving / not Ready: goal ignored
        self.assertAlmostEqual(self.up.z, z_hold, places=3)

    def test_z_r_clearance(self):
        st = self.home()
        # R is out (20 mm): Z may not go below the clearance height.
        st = self.run_for(3, goal={"home": 0, "z_fw": Z_LO + 10, "r_fw": st.r_fw, "grip": 0})
        self.assertTrue(st.guard)
        self.assertGreater(self.up.z, Z_LIM[1] - 25 - 3)
        # Stow R, then Z may go down; R may not extend while Z is low.
        st = self.run_for(2, goal={"home": 0, "z_fw": st.z_fw, "r_fw": R_LO, "grip": 0})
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
        self.run_for(1.2)
        self.up.state = 4  # ABORTED
        st = self.run_for(0.1)
        self.assertEqual(st.state, FAULT)
        self.assertFalse(st.drive_ok)
        self.assertIn("stop", self.up.calls)


if __name__ == "__main__":
    unittest.main()
