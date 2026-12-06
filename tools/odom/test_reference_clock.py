import random
import unittest

from tools.odom.reference_clock import map_reference_clock


class ReferenceClockTest(unittest.TestCase):
    def test_tighter_later_event_bounds_earlier_frames_and_extrapolation(self):
        events = [dict(tracker_s=10,host_before_s=100,host_after_s=100.01),
                  dict(tracker_s=20,host_before_s=110.002,host_after_s=110.002)]
        rows = [dict(tracker_s=t,marker='A') for t in (9,10,15,20,25)]
        out,stats = map_reference_clock(rows,events,100)
        self.assertEqual(stats['extrapolated_timestamps'],2)
        self.assertAlmostEqual(stats['max_conversion_bound_ms'],1.1)
        for src,mapped in zip(rows,out):
            self.assertAlmostEqual(mapped['host_s'],90.002+src['tracker_s'])
        self.assertNotIn('host_s',rows[0])

    def test_all_feasible_varying_rate_queries_stay_inside_reported_bound(self):
        rng = random.Random(581)
        tracker = [4000.+i*.05 for i in range(100)]
        for _ in range(40):
            truth = [134.]
            for a,b in zip(tracker,tracker[1:]):
                truth.append(truth[-1]+(b-a)*(1+rng.uniform(-100e-6,100e-6)))
            events = [dict(tracker_s=tracker[i],host_before_s=truth[i]-rng.uniform(0,.001),
                           host_after_s=truth[i]+rng.uniform(0,.001)) for i in (5,24,55,86)]
            mapped,stats = map_reference_clock([dict(tracker_s=t) for t in tracker],events,100)
            self.assertLessEqual(max(abs(r['host_s']-t) for r,t in zip(mapped,truth))*1000,
                                 stats['max_conversion_bound_ms'])

    def test_reject_inconsistent_clock_and_misordered_events(self):
        events = [dict(tracker_s=1,host_before_s=5,host_after_s=5.0001),
                  dict(tracker_s=2,host_before_s=6.02,host_after_s=6.021)]
        for invalid in (events,events[::-1]):
            with self.assertRaises(ValueError):
                map_reference_clock([],invalid,100)
