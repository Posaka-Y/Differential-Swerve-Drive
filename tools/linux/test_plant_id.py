import json
import math
from pathlib import Path
import tempfile
import unittest

import plant_id


def _write_synthetic_manual_jsonl(
    path: Path,
    *,
    td_s: float,
    tau_v_s: float,
    kv: float = 1.10,
    rpms: tuple[float, ...] = (-100.0, 200.0, -300.0),
    include_pose_fb: bool = True,
    dt_odom: float = 0.01,
) -> None:
    """Generate a synthetic manual.jsonl following first-order + delay plant dynamics."""
    records: list[dict] = []
    t_cur = 100.0
    steps_meta: list[tuple[int, float, float, float, float, float, float]] = []

    idx = 0
    for rpm in rpms:
        # Pre-rest 0.5 s
        records.append({
            'event': 'float_step',
            't': t_cur,
            'index': idx,
            'kind': 'rest',
            'rpm': 0.0,
            'deg': 0.0,
            'seconds': 0.5,
            'ramp_rpm_s': None,
        })
        t_cur += 0.5
        idx += 1

        # Drive step with trapezoid ramp up + hold + partial ramp down ending with non-zero stop speed
        ramp = 400.0
        dur = 2.0
        t0 = t_cur
        t1 = t_cur + dur
        records.append({
            'event': 'float_step',
            't': t0,
            'index': idx,
            'kind': 'drive',
            'rpm': rpm,
            'deg': 0.0,
            'seconds': dur,
            'ramp_rpm_s': ramp,
        })
        if include_pose_fb:
            t_pf = t0
            while t_pf < t1 - 1e-6:
                elapsed = t_pf - t0
                mag = min(abs(rpm), ramp * elapsed, max(25.0, ramp * (dur - elapsed)))
                cmd_rpm = math.copysign(mag, rpm)
                records.append({
                    'event': 'pose_fb',
                    't': t_pf,
                    'step': idx,
                    'mode': 'on',
                    'cmd_rpm': round(cmd_rpm, 3),
                    'travel_deg': 0.0,
                })
                t_pf += 0.05
        steps_meta.append((idx, t0, t1, rpm, 0.0, dur, ramp))
        t_cur = t1
        idx += 1

    # Final rest 0.6 s
    records.append({
        'event': 'float_step',
        't': t_cur,
        'index': idx,
        'kind': 'rest',
        'rpm': 0.0,
        'deg': 0.0,
        'seconds': 0.6,
        'ramp_rpm_s': None,
    })
    t_end_all = t_cur + 0.6

    # Dense command curve for clean synthetic plant ground-truth integration
    cmd_t: list[float] = []
    cmd_vx: list[float] = []
    cmd_vy: list[float] = []
    for t in [100.0 + k * 0.002 for k in range(int((t_end_all - 100.0) / 0.002) + 1)]:
        v = 0.0
        for _, t0, t1, rpm, _, dur, ramp in steps_meta:
            if t0 <= t < t1:
                elapsed = t - t0
                if include_pose_fb:
                    mag = min(abs(rpm), ramp * elapsed, max(25.0, ramp * (dur - elapsed)))
                else:
                    mag = min(abs(rpm), ramp * elapsed, ramp * max(0.0, dur - elapsed))
                v = math.copysign(mag, rpm) * plant_id.V_PER_RPM
                break
        cmd_t.append(t)
        cmd_vx.append(v)
        cmd_vy.append(0.0)

    eval_t = [100.0 + k * dt_odom for k in range(int((t_end_all - 100.0) / dt_odom) + 1)]
    sim_vx, sim_vy = plant_id.simulate_first_order_delay(
        cmd_t, cmd_vx, cmd_vy, eval_t, td_s=td_s, tau_v_s=tau_v_s, kv=kv
    )

    x_mm = 0.0
    y_mm = 0.0
    odom_rows = []
    for k, t in enumerate(eval_t):
        if k > 0:
            dt = eval_t[k] - eval_t[k - 1]
            x_mm += sim_vx[k] * dt * 1000.0
            y_mm += sim_vy[k] * dt * 1000.0
        odom_rows.append({
            'odom_rec': {
                'id': '0x304',
                'capture_us': int(round(t * 1e6)),
                'received_monotonic_s': t,
                'value': {
                    'x_mm': round(x_mm, 3),
                    'y_mm': round(y_mm, 3),
                    'yaw_deg': 0.0,
                    'vx_mps': round(sim_vx[k], 5),
                    'vy_mps': round(sim_vy[k], 5),
                    'validity': 63,
                },
            }
        })

    # Merge chronologically
    all_rows = []
    for r in records:
        all_rows.append((r['t'], r))
    for r in odom_rows:
        all_rows.append((r['odom_rec']['received_monotonic_s'], r))
    all_rows.sort(key=lambda item: item[0])

    with path.open('w', encoding='utf-8') as f:
        for _, r in all_rows:
            f.write(json.dumps(r) + '\n')


class PlantIdTest(unittest.TestCase):
    def test_synthetic_system_identification_recovers_td_tau_kv_and_coasting(self):
        true_td = 0.072
        true_tau = 0.026
        true_kv = 1.12
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / 'run1' / 'manual.jsonl'
            p2 = Path(tmp) / 'run2' / 'manual.jsonl'
            p1.parent.mkdir(parents=True)
            p2.parent.mkdir(parents=True)
            _write_synthetic_manual_jsonl(
                p1, td_s=true_td, tau_v_s=true_tau, kv=true_kv, rpms=(-80.0, 160.0), include_pose_fb=True
            )
            _write_synthetic_manual_jsonl(
                p2, td_s=true_td, tau_v_s=true_tau, kv=true_kv, rpms=(-240.0, 300.0), include_pose_fb=True
            )

            out_json = Path(tmp) / 'report.json'
            rc = plant_id.main([str(p1), str(p2.parent), '--json', str(out_json)])
            self.assertEqual(rc, 0)
            res = json.loads(out_json.read_text(encoding='utf-8'))

            p = res['plant']
            self.assertAlmostEqual(p['td_s'], true_td, delta=0.004)
            self.assertAlmostEqual(p['tau_v_s'], true_tau, delta=0.004)
            self.assertAlmostEqual(p['kv'], true_kv, delta=0.03)
            self.assertLess(p['rmse_mps'], 0.015)

            c = res['coasting']
            self.assertGreater(len(c['samples']), 0)
            self.assertLess(c['sim_rmse_mm'], 3.0)
            self.assertGreater(len(res['speed_bands']), 2)

    def test_synthetic_fallback_without_pose_fb_events(self):
        true_td = 0.055
        true_tau = 0.018
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'manual.jsonl'
            _write_synthetic_manual_jsonl(
                p, td_s=true_td, tau_v_s=true_tau, kv=1.0, rpms=(-120.0, 220.0), include_pose_fb=False
            )
            trace = plant_id.load_run_trace(p)
            fit = plant_id.identify_first_order_delay([trace], fit_gain=False)
            self.assertAlmostEqual(fit.td_s, true_td, delta=0.004)
            self.assertAlmostEqual(fit.tau_v_s, true_tau, delta=0.004)
            self.assertAlmostEqual(fit.kv, 1.0, places=4)
            self.assertLess(fit.rmse_mps, 0.015)

    @unittest.skipUnless(plant_id.DEFAULT_LOG_ROOT.is_dir(), 'Real lab logs not present')
    def test_real_lab_logs_r03_to_r10_identification_and_300rpm_coasting(self):
        paths = [plant_id.DEFAULT_LOG_ROOT / name / 'manual.jsonl' for name in plant_id.DEFAULT_RUN_NAMES]
        res = plant_id.analyze_logs(paths)
        p = res['plant']
        c = res['coasting']
        self.assertGreaterEqual(p['td_s'], 0.050)
        self.assertLessEqual(p['td_s'], 0.100)
        self.assertGreaterEqual(p['tau_v_s'], 0.005)
        self.assertLessEqual(p['tau_v_s'], 0.050)
        self.assertLess(p['rmse_mps'], 0.050)
        self.assertIsNotNone(c['mean_real_300rpm_mm'])
        self.assertIsNotNone(c['mean_sim_300rpm_mm'])
        # 300 rpm coasting ~23 mm reproduced closely by identified model
        self.assertAlmostEqual(c['mean_real_300rpm_mm'], 23.0, delta=4.0)
        self.assertAlmostEqual(c['mean_sim_300rpm_mm'], c['mean_real_300rpm_mm'], delta=3.0)


if __name__ == '__main__':
    unittest.main()
