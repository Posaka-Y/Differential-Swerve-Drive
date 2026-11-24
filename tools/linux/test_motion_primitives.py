import math
import subprocess
from pathlib import Path

import pytest

from motion_primitives import curve, spin, straight


@pytest.fixture(scope='module')
def checker(tmp_path_factory):
    root = Path(__file__).resolve().parents[2] / 'central_firmware'
    output = tmp_path_factory.mktemp('motion') / 'check'
    subprocess.run(['c++', '-std=c++11', '-I', root/'include',
                    Path(__file__).with_name('motion_reference_check.cpp'),
                    root/'src/control/swerve_coordinator.cpp', root/'src/control/steer_trajectory.cpp',
                    '-o', output], check=True)
    return output


@pytest.mark.parametrize('source', [
    lambda: straight(-.2, .03, .1, .01),
    lambda: spin(-1.2, .12, .3, .01),
    *(lambda a=a, h=h: curve(a, .25, -math.tau, h, .03, .1, .01)
      for a in (.25, .5) for h in ('fixed', 'tangent')),
])
def test_reference(checker, source):
    rows = list(source())
    assert rows[0][1:] == (0,)*6
    assert rows[-1][4:] == (0,)*3
    if rows[-1].x_m < -.1:
        assert rows[-1].x_m == pytest.approx(-.2)
    elif all(r.x_m == 0 for r in rows):
        assert rows[-1].yaw_rad == pytest.approx(-1.2)
        assert max(abs(r.omega_rad_s) for r in rows) <= .12
    else:
        assert math.hypot(*rows[-1][1:3]) < 1e-10
        assert rows[-1].yaw_rad == pytest.approx(-math.tau if any(r.omega_rad_s for r in rows) else 0)
    for a, b in zip(rows, rows[1:]):
        dt = b.t_s-a.t_s
        def world(r):
            c, s = math.cos(r.yaw_rad), math.sin(r.yaw_rad)
            return c*r.vx_body_mps-s*r.vy_body_mps, s*r.vx_body_mps+c*r.vy_body_mps, r.omega_rad_s
        for delta, va, vb in zip((b[i]-a[i] for i in (1, 2, 3)), world(a), world(b)):
            assert abs(delta - dt*(va+vb)/2) < 5e-6
        if a.x_m == b.x_m == a.y_m == b.y_m == 0:
            assert abs(b.omega_rad_s-a.omega_rad_s) <= .3*dt + 1e-12
    subprocess.run([checker], input=''.join(' '.join(map(str,(r.t_s,*r[4:])))+'\n' for r in rows),
                   text=True, check=True)


def test_quarter_arc_and_short_spin():
    for heading in ('fixed', 'tangent'):
        arc = list(curve(.4, .4, math.pi/2, heading, .05, .1, .013))
        assert arc[-1][1:4] == pytest.approx((.4, .4, math.pi/2 if heading == 'tangent' else 0))
    rows = list(spin(.01, 1., .2, .013))
    assert rows[-1].yaw_rad == .01
    assert rows[-1].t_s == pytest.approx(2*math.sqrt(.01/.2))
    assert max(row.omega_rad_s for row in rows) <= math.sqrt(.01*.2)
