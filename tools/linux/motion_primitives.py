"""Offline reference paths in the start-pose frame (+x forward, +y left)."""
import argparse
import bisect
import csv
import math
import sys
from typing import NamedTuple


class Sample(NamedTuple):
    t_s: float
    x_m: float
    y_m: float
    yaw_rad: float
    vx_body_mps: float
    vy_body_mps: float
    omega_rad_s: float


def positive(*values):
    if not all(math.isfinite(v) and v > 0 for v in values):
        raise ValueError("expected positive finite dimensions, limits and period")


def profile(distance, speed, accel, dt):
    """Exact rest-to-rest triangular/trapezoidal law, including final stop."""
    positive(distance, speed, accel, dt)
    peak = min(speed, math.sqrt(distance * accel))
    ramp = peak / accel
    duration = distance / peak + ramp
    for i in range(math.ceil(duration / dt)):
        t = i * dt
        if t >= duration:
            break
        if t < ramp:
            yield t, accel * t*t / 2, accel * t
        elif t < duration - ramp:
            yield t, peak * (t - ramp / 2), peak
        else:
            left = duration - t
            yield t, distance - accel * left*left / 2, min(peak, accel * left)
    yield duration, distance, 0.0


def straight(distance, speed, accel, dt):
    sign = math.copysign(1, distance)
    for t, s, v in profile(abs(distance), speed, accel, dt):
        yield Sample(t, sign*s, 0, 0, sign*v, 0, 0)


def spin(angle, speed, accel, dt):
    sign = math.copysign(1, angle)
    for t, s, v in profile(abs(angle), speed, accel, dt):
        yield Sample(t, 0, 0, sign*s, 0, 0, sign*v)


def curve(a, b, sweep, heading, speed, accel, dt):
    """Semiaxes in metres. Start tangent is +x. Negative sweep turns right."""
    positive(a, b, abs(sweep))
    if heading not in ('fixed', 'tangent'):
        raise ValueError("heading must be fixed or tangent")
    turns = abs(sweep)
    sign = math.copysign(1, sweep)
    # Invert arc length with a midpoint quadrature table in eccentric angle.
    n = max(1, math.ceil(turns / 0.001))
    step = turns / n
    lengths = [0.0]
    for i in range(n):
        mid = (i + 0.5) * step
        lengths.append(lengths[-1] + step * math.hypot(a*math.cos(mid), b*math.sin(mid)))
    for t, s, v in profile(lengths[-1], speed, accel, dt):
        i = min(n-1, bisect.bisect_right(lengths, s)-1)
        u = step * (i + (s-lengths[i]) / (lengths[i+1]-lengths[i]))
        dx, dy = a*math.cos(u), sign*b*math.sin(u)
        norm = math.hypot(dx, dy)
        tangent = math.atan2(dy, dx)
        if heading == 'tangent':
            yaw = sign*u + math.remainder(tangent-sign*u, math.tau)
            vx, vy, omega = v, 0, sign*v*a*b / norm**3
        else:
            yaw = omega = 0
            vx, vy = v*dx/norm, v*dy/norm
        yield Sample(t, a*math.sin(u), sign*b*(1-math.cos(u)), yaw, vx, vy, omega)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='kind', required=True)
    for kind in ('straight', 'spin', 'arc', 'ellipse'):
        p = modes.add_parser(kind)
        p.add_argument('--dt', type=float, default=.01, help='sample interval (s)')
        unit = 'rad' if kind == 'spin' else 'm'
        p.add_argument('--speed', required=True, type=float, help=f'peak speed ({unit}/s)')
        p.add_argument('--accel', required=True, type=float, help=f'ramp acceleration ({unit}/s²)')
        if kind == 'straight':
            p.add_argument('--distance', required=True, type=float, help='signed metres')
        elif kind == 'spin':
            p.add_argument('--angle', required=True, type=float, help='signed radians')
        else:
            p.add_argument('--sweep', type=float, default=math.tau, help='signed eccentric angle (rad)')
            p.add_argument('--heading', choices=['fixed', 'tangent'], required=True)
            if kind == 'arc':
                p.add_argument('--radius', required=True, type=float)
            else:
                p.add_argument('--semiaxes', required=True, nargs=2, type=float, metavar=('A_M','B_M'))
    args = parser.parse_args()
    timing = args.speed, args.accel, args.dt
    if args.kind == 'straight':
        rows = straight(args.distance, *timing)
    elif args.kind == 'spin':
        rows = spin(args.angle, *timing)
    else:
        axes = (args.radius, args.radius) if args.kind == 'arc' else args.semiaxes
        rows = curve(*axes, args.sweep, args.heading, *timing)
    writer = csv.writer(sys.stdout)
    try:
        first = next(rows)
        writer.writerow(Sample._fields)
        writer.writerow(first)
        writer.writerows(rows)
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
