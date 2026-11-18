import math,unittest
from swing_profiles import continuous_trajectory,leg_spec

class ContinuousSweep(unittest.TestCase):
    def test_span_and_nonstop_zero_crossings(self):
        a=math.pi/4;r=continuous_trajectory(a,1.25,4)
        self.assertLess(len(r)/50,30)
        self.assertAlmostEqual(r[-1][2],0)
        self.assertLessEqual(max(abs(x[2]) for x in r),a+1e-12)
        for i in range(1,5):
            leg=[x for x in r if x[1]==f'sweep_{i}']
            near=min(leg,key=lambda x:abs(x[2]))
            self.assertGreater(abs(near[3]),1.2)
            self.assertAlmostEqual(abs(leg[-1][2]),a)
            self.assertAlmostEqual(leg[-1][3],0)
        self.assertGreater(leg_spec(2*a,1.25,4)['cruise_s'],.76)
    def test_slow_approach_return_and_bounds(self):
        r=continuous_trajectory(math.pi/4,1.25,4)
        for x in r:
            self.assertLessEqual(abs(x[3]),1.25+1e-10)
            self.assertLessEqual(abs(x[4]),4+1e-10)
            if x[1] in ('approach_negative','return_zero'):self.assertLessEqual(abs(x[3]),.2+1e-10)

if __name__=='__main__':unittest.main()
