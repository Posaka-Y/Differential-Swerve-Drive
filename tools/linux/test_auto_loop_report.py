import json
import tempfile
import unittest
from pathlib import Path

import auto_loop_report as alr


def seg(t0, dyaw, dd, err, steer=5.0, peak=(0.1, 0.1, 30)):
    unit = dict(steer=dict(rate_std_dps=steer), wheel=dict(ripple_std_rpm=3.0))
    return dict(t0=t0, t1=t0 + 5, units={'1': unit, '2': unit, '3': unit},
                body=dict(dx_mm=600, dyaw_deg=dyaw, dy_mm=dd, yaw_rate_peak=list(peak)),
                yaw_hold=dict(error_abs_p95_deg=err, at_max_fraction=0.05),
                lidar=dict(wall0=dict(dyaw_deg=dyaw, lateral_mm=dd, d_range_during_mm=3)))


class ReportTest(unittest.TestCase):
    def make(self, segments, starts):
        d = Path(tempfile.mkdtemp())
        (d / 'summary.json').write_text(json.dumps(dict(segments=segments)))
        (d / 'events.jsonl').write_text(''.join(json.dumps(e) + '\n' for e in starts + [dict(event='straight_end', reason='automatic plan completed')]))
        return d

    def start(self, k, t, kp):
        return dict(event='auto_trial_start', t_rel=t, trial=k, trial_name=f't{k}', wheel_rpm=30, leg_m=0.6,
                    hold=dict(kp=kp, ki=0.5, max_ratio=0.2, tau_s=0.25))

    def test_scores_trials_and_proposes_from_best(self):
        d = self.make([seg(10, 0.6, 12, 1.5), seg(20, -0.5, 10, 1.4), seg(40, 0.05, 2, 0.6), seg(50, 0.04, -1, 0.5)],
                      [self.start(0, 9, 1.0), self.start(1, 39, 1.5)])
        rows, _ = alr.trial_rows(d)
        self.assertEqual(len(rows), 2)
        self.assertLess(rows[1]['score'], rows[0]['score'])
        plan, why = alr.propose(rows)
        self.assertEqual(plan['based_on'], 't1')
        self.assertIn('repeat', why)
        self.assertEqual(plan['trials'][0]['hold']['kp'], 1.5)

    def test_oscillation_lowers_kp_and_transient_raises_it(self):
        d = self.make([seg(10, 0.1, 2, 1.6, peak=(0.8, 0.6, 30)), seg(20, 0.1, 2, 1.5)], [self.start(0, 9, 2.0)])
        plan, why = alr.propose(alr.trial_rows(d)[0])
        self.assertAlmostEqual(plan['trials'][1]['hold']['kp'], 1.6)
        d = self.make([seg(10, 0.1, 2, 1.6), seg(20, 0.1, 2, 1.5)], [self.start(0, 9, 1.0)])
        plan, why = alr.propose(alr.trial_rows(d)[0])
        self.assertAlmostEqual(plan['trials'][1]['hold']['kp'], 1.25)

    def test_incomplete_trial_is_not_used(self):
        d = self.make([seg(10, 0.1, 2, 0.5)], [self.start(0, 9, 1.0)])
        rows, _ = alr.trial_rows(d)
        self.assertIn('incomplete', rows[0]['flags'])
        self.assertIsNone(alr.propose(rows)[0])


if __name__ == '__main__':
    unittest.main()
