import json
import math
import tempfile
import unittest
from pathlib import Path

import odom_leg_analysis as ola


def synth_log(plan, *, fused_scale=1.01, heading_deg=30.0, lateral_bulge_mm=0.0, boot_change_at=None):
    """plan: list of ('still', seconds) / ('move', mm along body +X, seconds).

    Physical motion is straight along the body X at a fixed yaw; counts follow the
    physical motion exactly (nominal geometry), the fused pose is scaled by
    fused_scale and may bulge sideways mid-leg.
    """
    lines, t, s = [], 0.0, 0.0      # s = physical along-track position
    seq = {'0x304': 0, '0x344': 0}
    h = math.radians(heading_deg)

    def emit(kind, value, t, boot=7):
        seq[kind] += 1
        lines.append(json.dumps(dict(odom_rec=dict(id=kind, boot=boot, sequence=seq[kind], capture_us=int(t * 1e6),
                                                   frame_epoch=1, config_revision=5, host_s=t, value=value))))

    for step in plan:
        dur = step[-1]
        n = int(round(dur / 0.01))
        for k in range(n):
            t += 0.01
            frac = (k + 1) / n
            if step[0] == 'move':
                s0 = s
                pos = s0 + step[1] * frac
                bulge = lateral_bulge_mm * math.sin(math.pi * frac)
            else:
                pos, bulge = s, 0.0
            boot = 8 if boot_change_at is not None and t >= boot_change_at else 7
            fx, fy = pos * fused_scale, bulge
            emit('0x304', dict(x_mm=fx * math.cos(h) - fy * math.sin(h), y_mm=fx * math.sin(h) + fy * math.cos(h),
                               yaw_deg=heading_deg, vx_mps=0, vy_mps=0, yaw_degps=0, flags=15, validity=63), t, boot)
            if seq['0x304'] % 2 == 0:   # counts at 50 Hz
                c = round(pos / ola.MM_PER_COUNT)
                emit('0x344', dict(counts=[0, -c, c]), t, boot)
        if step[0] == 'move':
            s += step[1]
    return '\n'.join(lines) + '\n'


class LegAnalysisTest(unittest.TestCase):
    def run_plan(self, plan, **kw):
        d = tempfile.mkdtemp()
        path = Path(d) / 'log.jsonl'
        path.write_text(synth_log(plan, **{k: v for k, v in kw.items() if k in ('fused_scale', 'heading_deg', 'lateral_bulge_mm', 'boot_change_at')}))
        return ola.analyze(path, kw.get('reference_mm'), kw.get('measured_mm'))

    def test_out_and_back_with_nudge_merged(self):
        plan = [('still', 3), ('move', 1000, 2.5), ('still', 3), ('move', 30, .3), ('still', 3),
                ('move', -1000, 2.5), ('still', 3), ('move', 1000, 2.5), ('still', 3)]
        r = self.run_plan(plan, measured_mm=[1030, 1000, 1000])
        self.assertEqual(len(r['legs']), 3)
        self.assertEqual(r['legs'][0]['merged_nudges'], 1)
        for leg in r['legs']:
            self.assertAlmostEqual(leg['fused_error_pct'], 1.0, delta=.05)     # injected +1% scale
            self.assertAlmostEqual(leg['wheel_error_mm'], 0, delta=.2)        # counts are exact
            self.assertAlmostEqual(abs(leg['fused']['dyaw_deg']), 0, delta=1e-6)
        # Body frame, not odom frame: the 30deg heading must not leak into dy.
        self.assertAlmostEqual(r['legs'][0]['fused']['dx_mm'], 1030 * 1.01, delta=.5)
        self.assertAlmostEqual(r['legs'][0]['fused']['dy_mm'], 0, delta=.5)
        self.assertAlmostEqual(r['legs'][1]['fused']['dx_mm'], -1010, delta=.5)
        self.assertAlmostEqual(r['fused_stats']['mean_error_pct'], 1.0, delta=.05)
        self.assertAlmostEqual(r['closure']['wheel_only']['norm_mm'], 1030, delta=.5)

    def test_short_dwell_is_not_an_endpoint(self):
        plan = [('still', 3), ('move', 500, 1.5), ('still', 1.0), ('move', 500, 1.5), ('still', 3)]
        r = self.run_plan(plan, reference_mm=1000)
        self.assertEqual(len(r['legs']), 1)                 # 1 s pause < 2 s rule
        self.assertAlmostEqual(r['legs'][0]['fused']['norm_mm'], 1010, delta=.5)

    def test_leading_nudge_dropped_and_path_bulge_reported(self):
        plan = [('still', 3), ('move', 40, .3), ('still', 3), ('move', 1000, 2.5), ('still', 3)]
        r = self.run_plan(plan, reference_mm=1000, lateral_bulge_mm=12.0, fused_scale=1.0)
        self.assertEqual(len(r['legs']), 1)
        self.assertAlmostEqual(r['legs'][0]['fused_error_mm'], 0, delta=.5)
        self.assertAlmostEqual(r['legs'][0]['fused_max_path_deviation_mm'], 12.0, delta=.3)

    def test_generation_change_rejected(self):
        plan = [('still', 3), ('move', 1000, 2.5), ('still', 3)]
        with self.assertRaises(SystemExit):
            self.run_plan(plan, boot_change_at=4.0)

    def test_wheel_only_turn_geometry(self):
        # Pure CCW rotation: right (J5 raw -) forward, left (J6 raw +) backward, J4 sees the 200 mm lever.
        arc = math.radians(90) * ola.TRACK_MM / 2
        c = round(arc / ola.MM_PER_COUNT)
        lateral = round(math.radians(90) * ola.LATERAL_X_MM / ola.MM_PER_COUNT)
        out = ola.wheel_only([(0, (0, 0, 0)), (1, (-lateral, -c, -c))])
        _, x, y, yaw = out[-1]
        self.assertAlmostEqual(math.degrees(yaw), 90, delta=.01)
        self.assertAlmostEqual(math.hypot(x, y), 0, delta=.05)


if __name__ == '__main__':
    unittest.main()
