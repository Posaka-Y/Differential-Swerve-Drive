import math
import unittest
from swing_profiles import leg_spec,leg_sample,smooth_trajectory


class Profiles(unittest.TestCase):
    def test_experiment_levels_reach_both_requested_peaks(self):
        for v,a in [(.1,.4),(.2,.4),(.3,.4),(.2,.2),(.2,.8)]:
            s=leg_spec(math.radians(25),v,a)
            self.assertTrue(s['requested_speed_reachable'])
            self.assertLessEqual(s['peak_velocity_radps'],v)
            self.assertGreater(s['peak_velocity_radps'],.99*v)
            self.assertLessEqual(s['peak_acceleration_radps2'],a)
            self.assertGreater(s['peak_acceleration_radps2'],.98*a)

    def test_short_move_reports_unreachable_speed(self):
        s=leg_spec(math.radians(5),.6,.8)
        self.assertFalse(s['requested_speed_reachable'])
        self.assertLess(s['peak_velocity_radps'],.6)

    def test_velocity_and_acceleration_match_position_derivatives(self):
        s=leg_spec(.4,.2,.4)
        for u in [.1,.3,.5,.7,.9]:
            t=s['duration_s']*u;h=1e-5
            q,v,a=leg_sample(t,s)
            q1,v1,_=leg_sample(t+h,s);q0,v0,_=leg_sample(t-h,s)
            self.assertAlmostEqual((q1-q0)/(2*h),v,places=7)
            self.assertAlmostEqual((v1-v0)/(2*h),a,places=7)

    def test_rest_to_rest_and_continuous_acceleration_at_joins(self):
        s=leg_spec(.4,.2,.4)
        for t in [0,s['duration_s']]:
            q,v,a=leg_sample(t,s)
            self.assertAlmostEqual(v,0.);self.assertAlmostEqual(a,0.)
        self.assertAlmostEqual(leg_sample(s['duration_s'],s)[0],.4)
        for t in [s['ramp_s']*s['stretch'],(s['ramp_s']+s['cruise_s'])*s['stretch']]:
            l=leg_sample(t-1e-7,s);r=leg_sample(t+1e-7,s)
            for x,y in zip(l,r):self.assertAlmostEqual(x,y,places=6)

    def test_full_swing_bounds_timing_and_capture_capacity(self):
        for v,a in [(.1,.2),(.1,.4),(.2,.4),(.3,.4),(.2,.2),(.2,.8)]:
            rows=smooth_trajectory(math.radians(25),v,a)
            self.assertLess(len(rows)/50,30.)
            self.assertAlmostEqual(rows[-1][2],0.)
            self.assertTrue(all(abs(r[2])<=math.radians(25)+1e-9 for r in rows))
            self.assertTrue(all(abs(r[3])<=v+1e-9 and abs(r[4])<=a+1e-9 for r in rows))
            self.assertTrue(all(abs(r[0]-i/50)<1e-9 for i,r in enumerate(rows)))

if __name__=='__main__':unittest.main()
