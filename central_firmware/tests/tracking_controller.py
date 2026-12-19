"""Offline tracking experiment. Run at repo root with PYTHONPATH=.:tools/linux."""
import argparse
import json
from functools import lru_cache
from math import atan2, cos, hypot, pi, sin, tanh
from pathlib import Path

import numpy as np
from scipy.linalg import expm, solve_discrete_are
from scipy.optimize import least_squares, minimize
from scipy.signal import lfilter


def trial(path, residual=False):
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

    if residual:
        err = -body([50.995, 16.394, 1.027382]).view(complex)
        t = ts[valid]
        if residual == "relative":
            pred = x[valid]+1j*y[valid]-err
            err = err*pred.conj()/np.maximum(abs(pred)**2, .2**2)
        return np.interp(np.arange(t[0], t[-1], .001), t, err)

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


def shape(residual=(), relative=False):
    """V2 aggregate velocity-to-ODOM model only. Do not cascade with steering."""
    from types import SimpleNamespace
    from path_planner import plan_from_dict
    from trajectory_follower import TrajectoryFollower, TrajectoryStop

    spec = json.loads(Path('output/sim-review/fig8-upper-20261217/plans/'
                           'cross08_t420.json').read_text())['trajectory']
    plan = plan_from_dict(spec)
    follower = TrajectoryFollower(plan, spec['follower'])
    pose = SimpleNamespace(x_mm=0., y_mm=0., yaw_deg=0.)
    follower.start(pose)
    p = v = u = 0j
    history = [0j]*51
    errors = []
    pole = np.exp(-1/16.394)
    for ms in range(28000):
        # ~13.4 ms command period and one tracking record per four commands.
        if ms == round(len(errors)*13.4):
            pose.x_mm, pose.y_mm = p.real*1000, p.imag*1000
            try:
                vx, vy, _ = follower.update(ms*.001, pose)
            except TrajectoryStop as reason:
                print("stopped", ms, reason)
                return
            u = complex(vx, vy)
            errors.append(follower.last['pos_err_mm'])
            if follower.done:
                break
        history.append(u)
        v = pole*v+(1-pole)*1.027382*history[-52]
        p += .001*(v + (residual[ms % len(residual)]*(v if relative else 1) if len(residual) else 0))
    assert follower.done
    print('shape samples, seconds, median/p95/max/std mm', len(errors[::4]), ms*.001,
          np.round([*np.percentile(errors[::4], [50, 95, 100]), np.std(errors[::4])], 3))


DT = .005
MODES = ('off', 'p2', 'p', 'p12', 'smith', 'predict', 'lqr', 'lqi', 'mpc', 'rate')


@lru_cache(None)
def design(a):
    # Local correction dynamics [y, v_lateral]. Faster inner pole omitted by
    # the controller only. The nonlinear plant below retains motor dynamics.
    z = expm(DT*np.array([[0., 1, 0], [0, -a, a], [0, 0, 0]]))
    A, B = z[:2, :2], z[:2, 2:]
    Q = np.diag([4.5**2, 0])
    P = solve_discrete_are(A, B, Q, [[1]])
    K = (B.T@P@A/(1+B.T@P@B))[0]
    ai = np.vstack([z[:2, :2], [DT, 0]])
    ai = np.column_stack((ai, [0., 0., 1.]))
    bi = np.vstack((B, [[0.]]))
    ip = solve_discrete_are(ai, bi, np.diag([4.5**2, 0, 4.5**2]), [[1]])
    ki = (bi.T@ip@ai/(1+bi.T@ip@bi))[0]

    # Condensed finite horizon QP, input box. Terminal DARE makes the
    # unconstrained solution coincide with LQR (a useful implementation test).
    n = 30
    H, F = np.eye(n), np.zeros((n, 2))
    M, G = np.eye(2), np.zeros((2, n))
    for i in range(n):
        M, G = A@M, A@G
        G[:, i] += B[:, 0]
        W = P if i+1 == n else Q
        H += G.T@W@G
        F += G.T@W@M
    free = np.linalg.solve(H, F)
    np.testing.assert_allclose(free[0], K, atol=1e-9)
    return A, B[:, 0], K, ki, H, F, free


def mpc(x, limit, H, F, free):
    u = -free@x
    if max(abs(u)) <= limit:
        return u[0]
    f = F@x
    result = minimize(lambda v: (.5*v@(H@v)+v@f, H@v+f), np.clip(u, -limit, limit),
                      jac=True, bounds=[(-limit, limit)]*len(u), method='L-BFGS-B',
                      options={'gtol': 1e-8, 'ftol': 1e-12})
    assert result.success, result.message
    return result.x[0]


def clamp(v, limit):
    return max(-limit, min(limit, v))


def simulate(mode, a, seed=0, *, curve=False, delay=1, inertia=1., friction=1.,
             missing=False, limit=.2, initial=.02, speed=.8, blend=False,
             extra_limit=.5, velocity_noise=.015):
    """Constant forward speed, one equivalent parallel steering axis. SI except motor rpm."""
    A, B, K, Ki, H, F, free = design(a)
    y, vy, theta, rpm, filtered, current, integral, ramp = initial, 0., 0., 0., 0., 0., 0., 0.
    m = np.zeros(2)
    model = [m]
    accum = 0.
    ratio = 6*pi/180*8/11
    obs = [(y, vy)]
    commands = [(0., 0., 0.)]*delay
    noise = np.random.default_rng(seed).normal(size=(400, 2)) if seed else np.zeros((400, 2))
    err, corrections, track = [], [], []
    clipped = 0
    ref = lambda t: (.035*(1-cos(5*t)), .175*sin(5*t), .875*cos(5*t)) if curve else (0., 0., 0.)
    for i in range(400):
        t = i*DT
        yr, vr, ar = ref(t)
        if i % 2 == 0 and not (missing and i % 50 == 20):
            # One tick of measurement transport; no adjacent frame losses.
            pos, vel = obs[-1]
            pos += .0003*noise[i, 0]
            vel += velocity_noise*noise[i, 1]
            sample = max(0, i-1)
        obs.append((y, vy))
        e = pos-yr
        extra = 0.
        if mode in ('off', 'p2', 'p', 'p12'):
            u = -dict(off=0, p2=2, p=4.5, p12=12)[mode]*e
        elif speed <= .2:
            u = -4.5*e
            accum = 0.
        elif mode == 'predict':
            u = -4.5*(e+.01*vel)
        elif mode == 'smith':
            u = -4.5*(e+m[0]-model[max(0, sample-delay)][0])
        elif mode == 'rate':
            u = -4.5*e
            mag = hypot(speed, vr+u)
            if abs(u) < limit:
                extra = clamp(4.5*speed*(vr-vel)/mag, extra_limit)/mag
        else:
            yp, vp, _ = ref(sample*DT)
            x = np.array([pos-yp, vel-vp])
            # Propagate known commands up to the next available actuator slot.
            for j in range(sample-delay, i):
                x = A@x+B*(corrections[j] if j >= 0 else 0.)
            if mode == 'lqr':
                u = -K@x
            elif mode == 'lqi':
                u = -Ki[:2]@x-Ki[2]*accum
                if abs(u) < limit or u*x[0] > 0:
                    accum += DT*x[0]
            else:
                assert mode == 'mpc'
                u = mpc(x, limit, H, F, free)
        clipped += abs(u) >= limit-1e-7
        u = clamp(u, limit)
        corrections.append(u)
        if mode == 'smith':
            m = A@m+B*u
            model.append(m)
        rate = speed*ar/(speed**2+(vr+u)**2)+extra
        commands.append((atan2(vr+u, speed), clamp(rate, 3*pi), hypot(speed, vr+u)))
        target, ff, mag = commands[i]
        err.append(1000*abs(yr-y))
        track.append(abs(theta-target)*180/pi)
        if err[-1] > 150:
            raise ValueError('tracking stop', i, err[-1])
        for tick in range(5):
            angle = target+.001*tick*ff-theta
            gain = a
            if blend:
                hold = 24 if a == 6 else 33
                gain = hold+(a-hold)*min(1., abs(ff)*6/pi)
            request = gain*angle*min(1, abs(angle)/(.3*pi/180))+ff
            ramp += clamp(clamp(request, 3*pi)-ramp, .001*480*6*pi/180)
            filtered += (rpm-filtered)/3
            delta = ramp/ratio-filtered
            integral = clamp(integral+.05*delta, 2400)
            kp = 120 if a <= 24 else 92*(1+.4*min(1, abs(ramp)*30/pi/60))
            drive = clamp(kp*delta+integral, 4000)
            current += (drive-current)/11.82
            rpm += .001*(current-1.14*rpm-friction*343*tanh(rpm))/(2.889*inertia)
            theta += .001*ratio*rpm
            vy = mag*sin(theta)
            y += .001*vy
    return np.array([*np.percentile(err, [50, 95, 100]), np.percentile(err[50:], 95),
                     np.mean(np.diff(corrections)**2)**.5*1000, np.percentile(track, 95), clipped])


def cases():
    from itertools import product
    return [dict(seed=i+1, curve=True, delay=d, inertia=j, friction=f, missing=m, limit=b)
             for i, (d, j, f, m, b) in enumerate(product(
                 (1, 5), (.8, 1.3), (.6, 1.4), (False, True), (.04, .2)))]


def suite():
    for a in (6, 29.4):
        for mode in MODES:
            nominal = simulate(mode, a)
            trials = np.array([simulate(mode, a, **c) for c in cases()])
            print(a, mode, 'straight', nominal.round(3), 'curve med', np.median(trials, axis=0).round(3),
                  'primary sd', round(trials[:, 3].std(), 3), 'worst', trials.max(0).round(3))


def ablate():
    for a in (6, 29.4):
        for label, opts in [('base', {}), ('no velocity noise', dict(velocity_noise=0)),
                            ('no extra FF', dict(extra_limit=0)),
                            ('no frame loss', dict(missing=False)),
                            ('no tight saturation', dict(limit=.2))]:
            def scores(mode):
                return np.array([simulate(mode, a, **(c | opts)) for c in cases()])
            base = scores('p')
            extra = scores('rate')
            if label == 'no extra FF':
                np.testing.assert_array_equal(base, extra)
            print(a, label, 'P, rate, predicted p95 and paired rate improvement min/median/max',
                  np.round([np.median(x[:, 3]) for x in (base, extra, scores('predict'))], 3),
                  np.percentile(base[:, 3]-extra[:, 3], [0, 50, 100]).round(3))
        for mode in MODES[4:]:
            np.testing.assert_array_equal(simulate(mode, a, speed=.15), simulate('p', a, speed=.15))


def challenge():
    # Remove the arbitrary initial step and allow steering FF to schedule
    # the angle loop. A repeatable win here would challenge the P-only choice.
    for a in (6, 29.4):
        for mode in ('p2', 'p', 'rate', 'predict'):
            scores = np.array([simulate(mode, a, **(c | dict(blend=True, initial=0.,
                                                             seed=c['seed']+100)))
                               for c in cases()])
            print(a, mode, 'median', np.median(scores, axis=0).round(3), 'primary sd',
                  round(scores[:, 3].std(), 3), 'worst', scores.max(0).round(3))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('test', choices=('identify', 'margins', 'shape', 'suite', 'ablate', 'challenge'))
    parser.add_argument('paths', nargs='*', type=Path)
    args = parser.parse_args()
    if args.test == 'identify':
        identify(args.paths)
    elif args.test == 'shape':
        shape()
        for kind in ('absolute', 'relative'):
            for path in args.paths:
                print(kind, path.name)
                shape(trial(path, kind), kind == 'relative')
    elif args.test == 'margins':
        margins()
    elif args.test == 'challenge':
        challenge()
    elif args.test == 'ablate':
        ablate()
    else:
        suite()
