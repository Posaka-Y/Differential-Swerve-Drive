import unittest

import numpy as np

from trench_night_plan import FieldBrakeFour, route
from trench_ramp import BASE, GRID, passage, rank, evaluate


class TestRamp(unittest.TestCase):
    def test_defaults_and_stops(self):
        ref = FieldBrakeFour(2., "blue", field_margin=True)
        self.assertEqual(len(set(GRID)), 16)
        for a, b, c in GRID:
            plan = route(2., accel=a, brake=b, cap=c)
            self.assertEqual(plan.points, ref.points)
            self.assertEqual(len(plan.legs), 5)
            for leg, old in zip(plan.legs, ref.legs):
                self.assertEqual(leg.controls[0], old.controls[0])
                self.assertEqual(leg.controls[-1], old.controls[-1])
                if (a,b,c) == BASE:
                    self.assertEqual(leg.controls, old.controls)
        with self.assertRaises(ValueError):
            route(2., accel=1., brake=.7, cap=1.6)

    def test_crossing_speed_and_missing_exit(self):
        t = np.arange(0,16.01,.01)
        x = np.interp(t, np.arange(0,17,2), [0,2200]*4+[0])
        data = np.column_stack((t,x))
        entering, exiting, times = passage(data)
        np.testing.assert_allclose(entering, 1.1)
        np.testing.assert_allclose(exiting, 1.1)
        np.testing.assert_allclose(times, 2*(2.2-1.414)/1.1)
        self.assertIsNone(passage(data[:-160]))

    def test_reject_one_failure(self):
        row = dict(ok=True, correction="0", total_inside_s=22., seconds=50., min_gap_mm=70.)
        candidate = dict(row, correction="1", total_inside_s=20.)
        self.assertEqual(rank([row, candidate]), [1,0])
        self.assertEqual(rank([row, candidate, dict(candidate, ok=False)]), [0])

    def test_supply_round_trips(self):
        for a, b, c in (BASE, GRID[-1]):
            config = dict(speed=2., accel=a, brake=b, cap=c, supply=True)
            plan = route(**config)
            self.assertEqual(plan.home, complex(6.452, 3.462))
            self.assertEqual(plan.entry_legs, [0, 2, 4, 6])
            for j, y in zip(plan.entry_legs, plan.trench_ys, strict=True):
                for k, end in ((j, complex(3.5, y)), (j+1, complex(6.4, 3.462))):
                    ref = plan.sample(plan.starts[k]+plan.travel[k]+.5)
                    self.assertAlmostEqual(abs(plan.home+ref.position-end), 0.)
                    self.assertEqual(ref.velocity, 0j)
            t = np.arange(0, plan.duration+.005, .01)
            xy = np.array([-plan.sample(s).position*1000 for s in t])
            data = np.column_stack((t, xy.real, xy.imag, t*0))
            lane = dict(case="test", setting="0", preview_ms=0, rotation=0, mirrored=False, trench=config)
            stop = dict(phase=list(zip(t,t)), motion_s=plan.duration, reason="settled",
                        guard_mm=0., guard_deg=0., updates=1)
            row = evaluate(data, lane, stop, False)
            self.assertTrue(row["ok"])
            self.assertEqual([row[f"return{n}_mm"] for n in (3,4,2,1)], [0.]*4)
            self.assertAlmostEqual(sum(row[f"cycle{n}_s"] for n in (3,4,2,1)), plan.duration)
            interrupted = dict(stop, phase=stop["phase"][:-50], reason="tracking_guard")
            row = evaluate(data, lane, interrupted, False)
            self.assertFalse(row["ok"])
            self.assertIsNone(row["return1_mm"])

    def test_fast_leg_scoring(self):
        a,b,c = GRID[-1]
        config = dict(speed=2.,accel=a,brake=b,cap=c)
        lane = dict(case="test", setting="15", preview_ms=0, rotation=0, mirrored=False, trench=config)
        plan = route(**config)
        t = np.arange(0,plan.duration,.01)
        xy = np.array([-plan.sample(s).position*1000 for s in t])
        data = np.column_stack((t,xy.real,xy.imag,t*0))
        stop = dict(phase=list(zip(t,t)), motion_s=plan.duration, reason="settled",
                    guard_mm=30., guard_deg=1., updates=1)
        self.assertTrue(evaluate(data, lane, stop, False)["ok"])
        for bad in (dict(guard_mm=61.), dict(reason="tracking_guard"), dict(updates=0)):
            self.assertFalse(evaluate(data, lane, dict(stop, **bad), False)["ok"])


if __name__ == "__main__":
    unittest.main()
