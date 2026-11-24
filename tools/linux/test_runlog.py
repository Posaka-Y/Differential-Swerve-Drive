import gzip
import io
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path

import runlog


def state_frame(t_us, steer_deg, steer_rate, wheel, m1=100, m2=-100):
    return runlog.STATE.pack(5, 1, 9, 1, 1, t_us, round(steer_deg * 1000), round(steer_rate * 1000),
                             round(wheel * 1000), m1 * 1000, m2 * 1000, 1, 31, 0).hex()


def cmd_frame(seq, steer_deg, rate, wheel):
    return runlog.TRAJECTORY.pack(5, 1, seq, 10000, round(steer_deg * 1000), round(rate * 1000), 0,
                                  round(wheel * 1000), 0, 0).hex()


def synth(path, *, osc_hz=3.5, seconds=6.0):
    """Runner-format log: idle 1s, then 4s of travel with a steer oscillation, odom pose on another clock."""
    lines = []
    t0 = 1000.0
    for k in range(int(seconds * 100)):
        t = t0 + k * 0.01
        moving = 1.0 <= k * 0.01 < 5.0
        wheel = 20.0 if moving else 0.0
        rate = 20.0 * math.sin(2 * math.pi * osc_hz * k * 0.01) if moving else 0.0
        lines.append(dict(t=t, input=dict(lx=0, rx=0, ry=-0.5 if moving else 0, deadman=moving), mode='parallel', pending=None))
        lines.append(dict(t=t, hold=dict(active=moving, target_deg=0, error_deg=0.1, rate_rad_s=0, reference_rpm=wheel,
                                          applied_yaw_rpm=0.5 if moving else 0), yaw=dict(sign=-1, effective_sign=-1)))
        for u in (1, 2, 3):
            lines.append(dict(t=t, tx_id=hex(0x230 + u), data=cmd_frame(k, -60 + rate * 0.01, rate, wheel)))
            lines.append(dict(t=t + .002, id=hex(0x2B0 + u), data=state_frame(int(k * 1e4), -60, rate, wheel + 1)))
        lines.append(dict(odom_rec=dict(id='0x304', boot=3, sequence=k, capture_us=k * 10000, frame_epoch=1, config_revision=5,
                                        host_s=k * 0.01, value=dict(x_mm=200.0 * max(0, min(4, k * 0.01 - 1)), y_mm=0, yaw_deg=90.0,
                                                                     vx_mps=0, vy_mps=0, yaw_degps=0, flags=15, validity=63))))
        if k == 100:
            lines.append(dict(event='straight_motion_requested', t=t))
    lines.append(dict(t=t0, id='0x7ff', data='00'))
    path.write_text(''.join(json.dumps(l) + '\n' for l in lines))


class RunlogTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.log = self.dir / 'run.jsonl'
        synth(self.log)
        self.run = runlog.convert(self.log, self.dir / 'r')

    def test_layout_manifest_and_raw_preserved(self):
        m = json.loads((self.run / 'manifest.json').read_text())
        self.assertEqual(m['format'], 'dsd-runlog/1')
        self.assertEqual(m['unknown_frames'], {'rx 0x7ff': 1})
        self.assertAlmostEqual(m['channels']['u1_state']['rate_hz'], 100, delta=1)
        self.assertAlmostEqual(m['channels']['u1_state']['nyquist_hz'], 50, delta=1)
        with gzip.open(self.run / 'raw.jsonl.gz', 'rb') as f:
            self.assertEqual(f.read(), self.log.read_bytes())
        with self.assertRaises(SystemExit):
            runlog.convert(self.log, self.run)        # never overwrite

    def test_decoded_units_and_common_time(self):
        s = runlog.load(self.run, 'u2_state')
        self.assertAlmostEqual(s['t'][0], 0.002, places=6)          # t relative to the first runner line
        self.assertAlmostEqual(s['steer_deg'][0], -60)
        p = runlog.load(self.run, 'odom_pose')
        self.assertAlmostEqual(p['t'][150], 1.5, delta=0.011)       # host_s on another clock -> log order
        m = json.loads((self.run / 'manifest.json').read_text())
        self.assertGreater(m['odom_time_from_log_order'], 0)

    def test_course_feedback_columns_are_optional(self):
        old = runlog.load(self.run, 'yaw_fb')
        self.assertIsNone(old['course_lateral_bias_m'][0])
        log = self.dir / 'course.jsonl'
        log.write_text(json.dumps(dict(t=1000, hold=dict(
            course_lateral_bias_m=.012, course_wall_scan_t=999.98,
            course_wall_rejection='right wall unavailable'))) + '\n')
        feedback = runlog.load(runlog.convert(log, self.dir / 'course'), 'yaw_fb')
        self.assertEqual(feedback['course_lateral_bias_m'], [.012])
        self.assertEqual(feedback['course_wall_scan_t'], [999.98])
        self.assertEqual(feedback['course_wall_rejection'], ['right wall unavailable'])

    def test_summary_finds_segment_oscillation_and_body_motion(self):
        s = json.loads((self.run / 'summary.json').read_text())
        self.assertEqual(len(s['segments']), 1)
        seg = s['segments'][0]
        self.assertAlmostEqual(seg['t0'], 1.0, delta=0.02)
        self.assertAlmostEqual(seg['duration_s'], 4.0, delta=0.05)
        u = seg['units']['1']
        self.assertAlmostEqual(u['steer']['cmd_rate_peak'][0], 3.5, delta=0.1)
        self.assertGreater(u['steer']['cmd_rate_peak'][1], 0.5)
        self.assertAlmostEqual(u['wheel']['error_median_rpm'], 1.0, delta=0.01)
        # Pose x grows along +X of the odom frame while the body faces +90deg: body frame dy<0.
        self.assertAlmostEqual(seg['body']['dy_mm'], -800, delta=5)
        self.assertAlmostEqual(seg['body']['dx_mm'], 0, delta=1)
        self.assertLess(len(json.dumps(s)), 50000)

    def test_drive_load_matches_applied_command_and_counts_stall(self):
        cmd = dict(seq=[1, 2, 3], wheel_rpm=[-20, -10, 0])
        state = dict(t=[.10, .20, .30], applied_seq=[1, 2, 3], wheel_rpm=[-20, 0, 0])
        diag = dict(t=[.11, .21, .31, .40], drive_mode_cmd_raw=[-1000, -2000, 0, 4000])
        load = runlog.drive_load(cmd, state, diag, 0, 1)
        self.assertEqual(load['samples'], 2)
        self.assertEqual(load['rolling_samples'], 1)
        self.assertEqual(load['tracking_median'], .5)
        self.assertEqual(load['drive_cmd_abs_median_raw'], 1500)
        self.assertEqual(load['drive_cmd_per_measured_rpm_median_raw'], 50)

    def test_query_decimates_and_aggregates(self):
        out = io.StringIO()
        runlog.query(self.run, 'u1_state', ['steer_rate_dps'], 1.0, 3.0, max_rows=20, out=out)
        rows = out.getvalue().strip().splitlines()
        self.assertLessEqual(len(rows), 21)
        self.assertTrue(rows[0].startswith('t,steer_rate_dps'))
        out = io.StringIO()
        runlog.query(self.run, 'u1_state', ['wheel_rpm'], max_rows=6, agg=True, out=out)
        self.assertEqual(out.getvalue().splitlines()[0], 't0,t1,n,wheel_rpm_mean,wheel_rpm_min,wheel_rpm_max')

    def test_dominant_frequency(self):
        t = [k / 50 for k in range(500)]
        f, share, nyq = runlog.dominant_frequency(t, [math.sin(2 * math.pi * 7 * x) for x in t])
        self.assertAlmostEqual(f, 7, delta=0.1)
        self.assertGreater(share, 0.8)
        self.assertAlmostEqual(nyq, 25, delta=0.1)


if __name__ == '__main__':
    unittest.main()
