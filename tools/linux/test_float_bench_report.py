import json
import struct
import tempfile
import unittest
from pathlib import Path

import float_bench_report as fb
import runlog

SIGNS = {1: -1, 2: -1, 3: 1}


def state(t, unit, wheel_rpm, steer_deg=0.0):
    data = runlog.STATE.pack(1, 1, 1, 1, 1, int(t * 1e6), int(steer_deg * 1000), 0, int(wheel_rpm * 1000),
                             0, 0, 0, 0, 0)
    return dict(t=t, id=hex(0x2B0 + unit), data=data.hex())


def diag(t, unit, drive_raw, temp=30):
    data = bytearray(64)
    struct.pack_into('<hhHHhh', data, 32, 0, drive_raw, abs(drive_raw), abs(drive_raw), 0, 0)
    data[46] = temp
    struct.pack_into('<HHHH', data, 50, 1000, 1000, 1000, 1000)
    return dict(t=t, id=hex(0x2D0 + unit), data=bytes(data).hex())


def command(t, unit, wheel_rpm, steer_deg=0.0, steer_rate=0.0):
    data = runlog.TRAJECTORY.pack(1, 1, 1, 5000, int(steer_deg * 1000), int(steer_rate * 1000), 0,
                                  int(wheel_rpm * 1000), 0, 0)
    return dict(t=t, tx_id=hex(0x230 + unit), data=data.hex())


def odom(t, x_mm):
    return dict(t=t, odom_rec=dict(id='0x304', received_monotonic_s=t, value=dict(
        x_mm=x_mm, y_mm=0.0, yaw_deg=0.0, validity=63)))


def write(rows):
    f = tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False)
    for row in rows:
        f.write(json.dumps(row) + '\n')
    f.close()
    return f.name


def session(body_moves=False, id1_load=2.0, steer_only=False):
    rows = []
    for k in range(200):                         # 2 s at 100 Hz, body-forward 20 rpm
        t = k * 0.01
        for u in fb.UNITS:
            wheel = 0.0 if steer_only else 20.0 * SIGNS[u]
            rate = 30.0 if steer_only else 0.0
            rows.append(command(t, u, wheel, steer_deg=0.0, steer_rate=rate))
            measured = (3.0 if steer_only and u == 1 else 0.0) if steer_only else wheel * 0.98
            rows.append(state(t + 0.002, u, measured))
            rows.append(diag(t + 0.003, u, int(1000 * (id1_load if u == 1 else 1.0)) * (1 if wheel >= 0 else -1)))
        rows.append(odom(t + 0.004, (t * 300.0) if body_moves else 0.0))
    return write(rows)


class FloatBenchReportTest(unittest.TestCase):
    def tearDown(self):
        for path in getattr(self, 'paths', []):
            Path(path).unlink(missing_ok=True)

    def run_report(self, **kwargs):
        path = session(**kwargs)
        self.paths = getattr(self, 'paths', []) + [path]
        return fb.analyze(path, SIGNS)

    def test_relative_no_load_effort_by_body_direction(self):
        result = self.run_report()
        self.assertTrue(result['floated_check']['ok'])
        self.assertEqual(result['direction_labels'], 'body')
        band = result['units'][1]['bands']['F15-25']
        self.assertAlmostEqual(band['tracking'], 0.98, places=2)
        self.assertEqual(result['relative_drive_cmd']['F15-25'], {1: 2.0, 2: 1.0, 3: 1.0})
        self.assertEqual(set(result['units'][2]['bands']), {'F15-25'})

    def test_grounded_run_is_flagged(self):
        result = self.run_report(body_moves=True)
        self.assertFalse(result['floated_check']['ok'])
        self.assertGreater(result['floated_check']['body_path_m'], 0.5)

    def test_steer_only_motion_reports_coupling(self):
        result = self.run_report(steer_only=True)
        coupling = result['units'][1]['coupling_rpm']
        self.assertGreater(coupling['n'], 100)
        self.assertAlmostEqual(coupling['p95'], 3.0, places=2)
        self.assertEqual(result['units'][2]['coupling_rpm']['p95'], 0.0)

    def test_motor_sign_labels_without_alignment(self):
        path = session()
        self.paths = [path]
        result = fb.analyze(path)
        self.assertEqual(result['direction_labels'], 'motor')
        self.assertIn('m-15-25', result['units'][1]['bands'])
        self.assertIn('m+15-25', result['units'][3]['bands'])

    def test_steady_window_excludes_ramp(self):
        rows = []
        for k in range(100):
            t = k * 0.01
            for u in fb.UNITS:
                rows.append(command(t, u, SIGNS[u] * (5 + k * 0.3)))   # continuous ramp, never steady
                rows.append(state(t + 0.002, u, SIGNS[u] * (5 + k * 0.3)))
        path = write(rows)
        self.paths = [path]
        result = fb.analyze(path, SIGNS)
        self.assertEqual(result['units'][1]['bands'], {})


if __name__ == '__main__':
    unittest.main()
