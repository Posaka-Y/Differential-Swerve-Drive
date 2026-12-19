"""Offline tracking experiment. Run at repo root with PYTHONPATH=.:tools/linux."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares
from scipy.signal import lfilter


def trial(path):
    from tools.runlog.analysis import read

    _, start, _, channels = read(path)
    end = channels['trajectory_fb'][-1][0] - start

    def columns(name, *keys):
        rows = [(t-start, *(v[k] for k in keys)) for t, v in channels[name]
                if 0 <= t-start <= end and all(v[k] is not None for k in keys)]
        return np.array(rows).T

    t, vx, vy = columns('trajectory_fb', 'vx_cmd', 'vy_cmd')
    ts, x, y = columns('odom_pose', 'vx_mps', 'vy_mps')
    grid = np.arange(0, end, .001)
    cmd = np.interp(grid, t, vx+1j*vy)
    valid = (ts > .5) & (ts < end-.8)

    def body(p):
        delay, tau, gain = p
        pole = np.exp(-1/tau)
        vel = lfilter([1-pole], [1, -pole], cmd) * gain
        err = np.interp(ts-delay*.001, grid, vel) - x-1j*y
        return err[valid].view(float)

    # Closed loop from angle + rate FF to steering, not open motor dynamics.
    axes = []
    for i in (1, 2, 3):
        ct, angle, rate = columns(f'u{i}_cmd', 'steer_deg', 'steer_rate_dps')
        st, actual = columns(f'u{i}_state', 'steer_deg')
        angle = np.unwrap(angle, period=360)
        actual = angle[0] + np.unwrap((actual-angle[0]+180) % 360-180, period=360)
        good = (st > .5) & (st < end-.8)
        axes.append((np.interp(grid, ct, angle-angle[0]),
                     np.interp(grid, ct, rate), st[good], actual[good]-angle[0]))

    def steer(p):
        delay, tau = p
        b = 1-np.exp(-1/tau)
        # r[k+1]=(1-b)r[k]+b*(a*(target-angle)+FF), semi-implicit angle
        a = 29.4
        errors = []
        for target, rate, t, actual in axes:
            pred = lfilter([0, .001*b], [1, b-2+.001*b*a, 1-b], a*target+rate)
            errors.append(np.interp(t-delay*.001, grid, pred)-actual)
        return np.concatenate(errors)

    return body, steer


def identify(paths):
    for n, path in enumerate(paths):
        body, steer = trial(path)
        if not n:
            fit = least_squares(body, [30, 30, 1], bounds=([0, 1, .8], [120, 200, 1.2])).x
            rate = least_squares(steer, [10, 25], bounds=([0, 1], [100, 100])).x
            print('body (ms,ms,gain), steer (ms,ms)', fit, rate)
        for label, model, p, direct in [('body', body, fit, [0, .01, 1]),
                                         ('steer', steer, rate, [0, .01])]:
            err = model(p)
            print(path.name, label, len(err), 'rms direct/fit, std, p95, peak',
                  np.round([np.mean(model(direct)**2)**.5, np.mean(err**2)**.5,
                            err.std(), *np.percentile(abs(err), [95, 100])], 4))


def margins():
    w = np.geomspace(.1, 600, 30000)
    s = 1j*w
    for a in [6, 24, 29.4, 33]:
        for k in (2, 3.53, 4.5, 12):
            cases = []
            for j, drag, lag in [(2.515, .174, .0103), (2.889, 1.14, .0118),
                                 (3.065, .361, .0116)]:
                pi = (120 if a <= 24 else (128.8 if a == 29.4 else 92)) + 50/s
                motor = np.exp(-s*.001)/((j*s+drag)*(1+s*lag))
                rate = pi*motor/(1+pi*motor/(1+s*.002))
                angle = a*rate/(s+a*rate)
                holds = np.sinc(w*.005/np.pi)*np.sinc(w*.0025/np.pi)
                for delay in (.010, .040):
                    loop = k/s*angle*holds*np.exp(-s*delay)
                    crossings = np.flatnonzero(np.diff(abs(loop) > 1))
                    pm = 180 + np.degrees(np.unwrap(np.angle(loop))[crossings])
                    cases.append((min(pm), min(np.radians(pm)/w[crossings])*1000,
                                  max(abs(angle)), len(crossings)))
            print(a, k, 'min/max pm deg, extra delay ms, angle peak, crossings',
                  np.round(np.array(cases).min(0), 2), np.round(np.array(cases).max(0), 2))
