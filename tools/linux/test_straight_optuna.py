import json
import tempfile
import unittest
from pathlib import Path

import optuna

from straight_optuna import (compare, digest_packet, plan_for, propose, record,
                             review_packet, validation_plan)


class StudyTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.study = optuna.create_study(storage=f'sqlite:///{self.root}/study.db',
                                         sampler=optuna.samplers.TPESampler(seed=42))
        self.cfg = dict(condition_id='explore', controller_revision='controller', control_sha256='a'*64,
                        drive_tag='12345678', seed=42, review_every=3, front_stop_m=.6,
                        min_validation_improvement=.1, baseline_repeats=2, baseline_interval=4, holdout_pairs=3,
                        baseline=dict(wheel_rpm=8, leg_m=.35, hold=dict(kp=1., ki=.5, max_ratio=.2, tau_s=.25)),
                        bounds={'kp': [.75, 1.25], 'ki': [.25, .75]},
                        non_regression={'lidar_lateral_mm': 2., 'hold_err95_deg': .15,
                                        'steer_rate_std_max': 1., 'wheel_ripple_std_max': 1.})

    def evidence(self, folder, plan, angles, source, completed=True, bad_wheel=False):
        path = self.root / folder
        path.mkdir()
        cfg = self.cfg
        starts = [dict(event='auto_plan', plan=plan, control_sha256=cfg['control_sha256'],
                       drive_tag=cfg['drive_tag'], front_stop_m=.6, wheel_cap_rpm=8)]
        segments = []
        for i, (trial, angle) in enumerate(zip(plan['trials'], angles)):
            t = i * 100.
            starts.append(dict(event='auto_trial_start', t_rel=t, trial=i, trial_name=trial['name'],
                               wheel_rpm=trial['wheel_rpm'], leg_m=trial['leg_m'], hold=trial['hold']))
            starts.extend(dict(event='auto_leg_end', leg=leg) for leg in ('out', 'back'))
            for leg in (1, 25):
                units = {str(u): dict(steer={'rate_std_dps': 2.}, wheel={'ripple_std_rpm': 5. if bad_wheel else 1.})
                         for u in range(1, 4)}
                segments.append(dict(t0=t+leg, units=units, body={'max_abs_cross_track_mm': 8.},
                                     yaw_hold={'error_abs_p95_deg': .2},
                                     lidar={'wall0': dict(dyaw_deg=angle, lateral_mm=5., d_range_during_mm=8.)}))
        starts.append(dict(event='straight_end', reason='automatic plan completed' if completed else 'guard stop'))
        (path/'events.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in starts))
        (path/'summary.json').write_text(json.dumps(dict(segments=segments)))
        (path/'manifest.json').write_text(json.dumps(dict(source=dict(sha256=source))))
        return path

    def ask(self, n):
        path = self.root / f'plan-{n}.json'
        self.assertEqual(propose(self.study, self.cfg, path), n)
        return json.loads(path.read_text())

    def test_record_requires_matching_identity_and_unique_source(self):
        p = self.ask(0)
        bad = self.evidence('bad', dict(p, condition_id='other'), [1.], 'bad')
        with self.assertRaisesRegex(ValueError, 'provenance'):
            record(self.study, self.cfg, 0, bad)
        self.assertIsNotNone(record(self.study, self.cfg, 0, self.evidence('run0', p, [1.], 'same')))
        p = self.ask(1)
        with self.assertRaisesRegex(ValueError, 'already recorded'):
            record(self.study, self.cfg, 1, self.evidence('run1', p, [1.], 'same'))

    def test_failed_baseline_does_not_open_exploration(self):
        for n in range(2):
            p = self.ask(n)
            self.assertIsNone(record(self.study, self.cfg, n, self.evidence(f'run{n}', p, [1.], str(n), False)))
            self.study.set_user_attr('review', dict(cut=n+1, decision='continue'))
        p = self.ask(2)
        self.assertEqual(p['trials'][0]['hold'], self.cfg['baseline']['hold'])

    def test_checkpoint_and_frozen_holdout(self):
        for n in range(3):
            p = self.ask(n)
            record(self.study, self.cfg, n, self.evidence(f'run{n}', p, [1. - n*.1], str(n)))
        with self.assertRaisesRegex(ValueError, 'checkpoint'):
            self.ask(3)
        packet = review_packet(self.study, self.cfg)
        self.study.set_user_attr('review', dict(cut=3, decision='validate', packet_sha256=digest_packet(packet)))
        path = self.root / 'holdout.json'
        validation_plan(self.study, self.cfg, 'independent', path)
        plan = json.loads(path.read_text())
        with self.assertRaisesRegex(ValueError, 'already been frozen'):
            validation_plan(self.study, self.cfg, 'another', self.root/'other.json')
        reused = self.evidence('used', plan, [1., .5, .5, 1., 1., .5], '1')
        with self.assertRaisesRegex(ValueError, 'used for exploration'):
            compare(self.study, self.cfg, path, reused)
        heldout = self.evidence('holdout', plan, [1., .5, .5, 1., 1., .5], 'heldout')
        self.assertTrue(compare(self.study, self.cfg, path, heldout)['passes'])
        with self.assertRaisesRegex(ValueError, 'unconsumed'):
            compare(self.study, self.cfg, path, heldout)


if __name__ == '__main__':
    unittest.main()
