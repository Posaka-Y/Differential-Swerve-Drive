import unittest

from trench_night_plan import FieldBrakeFour, LocalPlan, route


class EntryTest(unittest.TestCase):
    def test_reference_and_stops(self):
        for speed in (1.5, 2.):
            base = FieldBrakeFour(speed, "blue", field_margin=True)
            same = route(speed)
            self.assertEqual(base.duration, same.duration)
            for a, b in zip(base.legs, same.legs, strict=True):
                self.assertEqual(a.controls, b.controls)
            for offset, brake in ((.08, 1.), (0., .85), (.08, .85)):
                plan = route(speed, offset, brake)
                for a, b in zip(base.legs, plan.legs, strict=True):
                    self.assertEqual(a.controls[0], b.controls[0])
                    self.assertEqual(a.controls[-1], b.controls[-1])
                self.assertEqual(plan.legs[-1].controls, base.legs[-1].controls)
                self.assertGreater(plan.duration, base.duration)

    def test_frame(self):
        for mirror in (False, True):
            adapter = LocalPlan(dict(trench=dict(speed=2.), mirrored=mirror))
            for i, y in enumerate(adapter.plan.trench_ys):
                p = adapter.sample(adapter.plan.starts[i]+adapter.plan.travel[i]+.1)
                self.assertAlmostEqual(p.x_m, adapter.plan.home.real-3.5)
                self.assertAlmostEqual(p.y_m, (y-adapter.plan.home.imag)*(1 if mirror else -1))
                self.assertEqual((p.vx_mps, p.vy_mps), (0., 0.))


if __name__ == "__main__":
    unittest.main()
