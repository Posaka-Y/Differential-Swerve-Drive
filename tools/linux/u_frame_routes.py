"""Closed-loop U-frame evaluation route generator and geometric validator.

Generates and validates grounded float-profile JSON plans for self-localization
and PoseFeedback evaluation starting and ending inside a U-frame (facing +x):
  - box:            back 1.50 m -> 0.50 m square outside -> forward 1.50 m
  - spin_translate: back 1.50 m -> L90 -> fwd 0.40 m -> R180 -> fwd 0.40 m -> L90 -> fwd 1.50 m
  - zigzag:         back 1.00 m -> 4x 0.40 m +-45 deg symmetric legs -> forward 1.00 m
  - sprint_brake:   3x (back 0.50 m + rest) -> forward 1.50 m
  - loop3:          back 1.50 m -> 3x (left 0.30 m -> right 0.30 m) -> forward 1.50 m

Coordinate & sign convention matches float_profile.py / pose_feedback.py:
  - +x forward (rpm > 0, deg = 0), +y left (rpm > 0, deg = +90)
  - spin rpm < 0 turns left (+yaw), spin rpm > 0 turns right (-yaw)
"""
import argparse
import json
import math
import os
import sys

from float_profile import (
    GROUND_PLAN_HARD_MAX_M,
    GROUND_YAW_HARD_MAX_DEG,
    MODULE_RADIUS_M,
    SPIN_CAP_RPM,
    SPIN_MODE_DWELL_S,
    WHEEL_RADIUS_M,
    check_ground_plan,
    validate,
)

RPM_PRESETS = (50, 75, 100, 150, 200)
ENDPOINT_REST_S = 1.5
SHORT_MID_REST_S = 0.2
LONG_MID_REST_S = 3.0
STEER_SECONDS = 2.5
STEER_SETTLE_DEG = 1.5
STEER_SETTLE_S = 0.1
CLOSURE_TOL = 1e-6
TRAVEL_MARGIN_M = 0.25
YAW_MARGIN_SPIN_DEG = 45.0
YAW_BOUND_NO_SPIN_DEG = 15.0
V_PER_RPM = 2.0 * math.pi * WHEEL_RADIUS_M / 60.0

SPIN_RPM_BY_PRESET = {
    50: 30.0,
    75: 30.0,
    100: 35.0,
    150: 40.0,
    200: 40.0,
}

ROUTE_DESCRIPTIONS = {
    'box': '後退 1.50 m → 左 0.50 m → 前進 0.50 m → 右 0.50 m → 後退 0.50 m → 前進 1.50 m (ロの字周回)',
    'spin_translate': '後退 1.50 m → 左 90°旋回 → 前進 0.40 m → 右 180°旋回 → 前進 0.40 m → 左 90°旋回 → 前進 1.50 m',
    'zigzag': '後退 1.00 m → 斜め ±45° 0.40 m×4 辺対称ジグザグ → 前進 1.00 m',
    'sprint_brake': '後退 0.50 m × 3 回 (途中 rest) → 前進 1.50 m 一気帰着',
    'loop3': '後退 1.50 m → (左 0.30 m → 右 0.30 m) × 3 往復 → 前進 1.50 m',
}
ROUTES = tuple(ROUTE_DESCRIPTIONS)


def _drive_ramp_rpm_s(rpm):
    return float(max(60, round(1.5 * abs(rpm))))


def _estimate_drive_s(distance_m, rpm, ramp_rpm_s):
    v_max = abs(rpm) * V_PER_RPM
    accel = ramp_rpm_s * V_PER_RPM
    t_ramp = v_max / accel
    d_ramp_pair = v_max * t_ramp
    if d_ramp_pair <= distance_m:
        t_nom = 2.0 * t_ramp + (distance_m - d_ramp_pair) / v_max
    else:
        t_nom = 2.0 * math.sqrt(distance_m / accel)
    # Account for the 6 rpm braking tail in FloatProfile._drive_rpm.
    return t_nom + 0.25


def _drive_timeout_s(distance_m, rpm, ramp_rpm_s):
    t_nom = _estimate_drive_s(distance_m, rpm, ramp_rpm_s)
    min_for_validate = 2.0 * abs(rpm) / ramp_rpm_s + 0.5
    timeout = max(t_nom * 1.5 + 1.5, min_for_validate, 1.5)
    if timeout > 20.0:
        raise ValueError(f'drive timeout {timeout:.2f} s exceeds float_profile 20 s limit')
    return round(timeout, 1)


def _estimate_spin_s(target_deg, spin_rpm):
    deg_per_s_per_rpm = math.degrees(V_PER_RPM / MODULE_RADIUS_M)
    mag = abs(spin_rpm)
    t_cruise = max(0.0, target_deg - 30.0) / (mag * deg_per_s_per_rpm)
    taper_end_deg = min(target_deg, 30.0)
    creep_deg = min(taper_end_deg, 30.0 * 10.0 / mag)
    t_taper = (30.0 / (mag * deg_per_s_per_rpm)) * math.log(taper_end_deg / creep_deg) if taper_end_deg > creep_deg else 0.0
    t_creep = max(0.0, creep_deg - 0.5) / (10.0 * deg_per_s_per_rpm)
    return SPIN_MODE_DWELL_S + t_cruise + t_taper + t_creep


def _spin_timeout_s(target_deg, spin_rpm):
    t_nom = _estimate_spin_s(target_deg, spin_rpm)
    timeout = max(t_nom * 1.5 + 1.5, 2.0)
    if timeout > 20.0:
        raise ValueError(f'spin timeout {timeout:.2f} s exceeds float_profile 20 s limit')
    return round(timeout, 1)


def _rest_step(seconds):
    return {'kind': 'rest', 'seconds': round(float(seconds), 2)}


def _steer_step(deg):
    return {
        'kind': 'steer',
        'deg': float(deg),
        'seconds': STEER_SECONDS,
        'settle_deg': STEER_SETTLE_DEG,
        'settle_s': STEER_SETTLE_S,
    }


def _drive_step(distance_m, rpm, deg=0.0):
    ramp = _drive_ramp_rpm_s(rpm)
    return {
        'kind': 'drive',
        'rpm': float(rpm),
        'deg': float(deg),
        'target_distance_m': round(float(distance_m), 4),
        'ramp_rpm_s': ramp,
        'seconds': _drive_timeout_s(distance_m, rpm, ramp),
    }


def _spin_step(target_deg, rpm):
    return {
        'kind': 'spin',
        'rpm': float(rpm),
        'target_deg': float(target_deg),
        'seconds': _spin_timeout_s(target_deg, rpm),
    }


def _build_steps(route, main_rpm, long_rest=False):
    if main_rpm not in RPM_PRESETS:
        raise ValueError(f'rpm must be one of {RPM_PRESETS}, got {main_rpm}')
    if route not in ROUTE_DESCRIPTIONS:
        raise ValueError(f'unknown route {route!r}; expected one of {ROUTES}')

    mid_rest_s = LONG_MID_REST_S if long_rest else SHORT_MID_REST_S
    side_rpm = float(round(0.6 * main_rpm))
    spin_rpm = float(SPIN_RPM_BY_PRESET[main_rpm])
    if spin_rpm > SPIN_CAP_RPM:
        raise ValueError(f'spin_rpm {spin_rpm} exceeds SPIN_CAP_RPM {SPIN_CAP_RPM}')

    steps = [_rest_step(ENDPOINT_REST_S)]
    current_steer = 0.0

    def add_rest(hold_deg=0.0):
        step = _rest_step(mid_rest_s)
        if hold_deg != 0.0:
            step['deg'] = float(hold_deg)
        steps.append(step)

    def add_drive(distance_m, rpm, deg=0.0, force_steer=False):
        nonlocal current_steer
        same_steer = (not force_steer) and (deg == current_steer)
        if len(steps) > 1 and steps[-1]['kind'] != 'rest':
            add_rest(hold_deg=deg if same_steer else 0.0)
        if not same_steer:
            steps.append(_steer_step(deg))
            current_steer = float(deg)
        steps.append(_drive_step(distance_m, rpm, deg=deg))

    def add_spin(target_deg, rpm):
        nonlocal current_steer
        if len(steps) > 1 and steps[-1]['kind'] != 'rest':
            add_rest()
        steps.append(_spin_step(target_deg, rpm))
        # Spin re-orients wheels into rotation posture; re-align before the next drive.
        current_steer = None

    if route == 'box':
        add_drive(1.50, -main_rpm, deg=0.0)
        add_drive(0.50, +side_rpm, deg=90.0)
        add_drive(0.50, +main_rpm, deg=0.0)
        add_drive(0.50, -side_rpm, deg=90.0)
        add_drive(0.50, -main_rpm, deg=0.0)
        add_drive(1.50, +main_rpm, deg=0.0)
    elif route == 'spin_translate':
        add_drive(1.50, -main_rpm, deg=0.0)
        add_spin(90.0, -spin_rpm)
        add_drive(0.40, +main_rpm, deg=0.0, force_steer=True)
        add_spin(180.0, +spin_rpm)
        add_drive(0.40, +main_rpm, deg=0.0, force_steer=True)
        add_spin(90.0, -spin_rpm)
        add_drive(1.50, +main_rpm, deg=0.0, force_steer=True)
    elif route == 'zigzag':
        add_drive(1.00, -main_rpm, deg=0.0)
        add_drive(0.40, -side_rpm, deg=-45.0)
        add_drive(0.40, -side_rpm, deg=+45.0)
        add_drive(0.40, +side_rpm, deg=-45.0)
        add_drive(0.40, +side_rpm, deg=+45.0)
        add_drive(1.00, +main_rpm, deg=0.0)
    elif route == 'sprint_brake':
        for _ in range(3):
            add_drive(0.50, -main_rpm, deg=0.0)
        add_drive(1.50, +main_rpm, deg=0.0)
    elif route == 'loop3':
        add_drive(1.50, -main_rpm, deg=0.0)
        for _ in range(3):
            add_drive(0.30, +side_rpm, deg=90.0)
            add_drive(0.30, -side_rpm, deg=90.0)
        add_drive(1.50, +main_rpm, deg=0.0)

    steps.append(_rest_step(ENDPOINT_REST_S))
    return steps


def _peak_wrapped_yaw_during_spin(yaw_start_deg, delta_yaw_deg):
    peak = max(abs(math.remainder(yaw_start_deg, 360.0)), abs(math.remainder(yaw_start_deg + delta_yaw_deg, 360.0)))
    # Check if the continuous yaw sweep passes through an odd multiple of 180 deg.
    lo = min(yaw_start_deg, yaw_start_deg + delta_yaw_deg)
    hi = max(yaw_start_deg, yaw_start_deg + delta_yaw_deg)
    k_start = math.ceil((lo - 180.0) / 360.0)
    k_end = math.floor((hi - 180.0) / 360.0)
    if k_start <= k_end:
        peak = 180.0
    return peak


def simulate_plan_closure(steps):
    """Simulate planned waypoints using PoseFeedback/FloatProfile geometry and check closure."""
    x = 0.0
    y = 0.0
    yaw_deg = 0.0
    max_radius_m = 0.0
    max_yaw_deg = 0.0
    total_distance_m = 0.0
    total_spin_deg = 0.0
    estimated_duration_s = 0.0
    timeout_duration_s = 0.0

    for step in steps:
        kind = step['kind']
        timeout_duration_s += float(step['seconds'])
        if kind == 'rest':
            estimated_duration_s += float(step['seconds'])
        elif kind == 'steer':
            estimated_duration_s += min(float(step['seconds']), 0.8)
        elif kind == 'drive':
            sign = 1.0 if step['rpm'] > 0 else -1.0
            deg = float(step.get('deg', 0.0))
            theta = math.radians(yaw_deg + deg)
            ux, uy = sign * math.cos(theta), sign * math.sin(theta)
            if 'target_distance_m' in step:
                dist = float(step['target_distance_m'])
                ramp = float(step.get('ramp_rpm_s', 80.0))
                estimated_duration_s += _estimate_drive_s(dist, step['rpm'], ramp)
            else:
                ramp = step.get('ramp_rpm_s')
                hold = step['seconds'] - (2.0 * abs(step['rpm']) / ramp if ramp else 0.0)
                ramp_s = (step['seconds'] - hold) / 2.0
                dist = abs(step['rpm']) * V_PER_RPM * (hold + ramp_s)
                estimated_duration_s += float(step['seconds'])
            x += ux * dist
            y += uy * dist
            total_distance_m += abs(dist)
            max_radius_m = max(max_radius_m, math.hypot(x, y))
        elif kind == 'spin':
            if 'target_deg' in step:
                target_deg = float(step['target_deg'])
                delta_yaw = -math.copysign(target_deg, step['rpm'])
                estimated_duration_s += _estimate_spin_s(target_deg, step['rpm'])
            else:
                omega = -(step['rpm'] / 60.0 * 2.0 * math.pi * WHEEL_RADIUS_M) / MODULE_RADIUS_M
                delta_yaw = math.degrees(omega * max(0.0, step['seconds'] - SPIN_MODE_DWELL_S))
                estimated_duration_s += float(step['seconds'])
            max_yaw_deg = max(max_yaw_deg, _peak_wrapped_yaw_during_spin(yaw_deg, delta_yaw))
            yaw_deg += delta_yaw
            total_spin_deg += abs(delta_yaw)
        else:
            raise ValueError(f'unknown step kind {kind!r}')

    closure_error_m = math.hypot(x, y)
    wrapped_yaw_deg = math.remainder(yaw_deg, 360.0)
    closure_yaw_error_deg = abs(wrapped_yaw_deg)
    closed = (
        closure_error_m < CLOSURE_TOL
        and closure_yaw_error_deg < CLOSURE_TOL
        and abs(yaw_deg) < CLOSURE_TOL
    )
    return {
        'x_m': x,
        'y_m': y,
        'yaw_deg': yaw_deg,
        'wrapped_yaw_deg': wrapped_yaw_deg,
        'closure_error_m': closure_error_m,
        'closure_yaw_error_deg': closure_yaw_error_deg,
        'closed': closed,
        'max_radius_m': max_radius_m,
        'max_yaw_deg': max_yaw_deg,
        'total_distance_m': total_distance_m,
        'total_spin_deg': total_spin_deg,
        'estimated_duration_s': round(estimated_duration_s, 1),
        'timeout_duration_s': round(timeout_duration_s, 1),
    }


def _safety_bounds(closure):
    if closure['max_radius_m'] > GROUND_PLAN_HARD_MAX_M:
        raise ValueError(
            f"route max radius {closure['max_radius_m']:.3f} m exceeds {GROUND_PLAN_HARD_MAX_M} m"
        )
    max_travel_m = min(GROUND_PLAN_HARD_MAX_M, round(closure['max_radius_m'] + TRAVEL_MARGIN_M, 2))
    if closure['max_yaw_deg'] > 0.0:
        max_yaw_deg = min(GROUND_YAW_HARD_MAX_DEG, round(closure['max_yaw_deg'] + YAW_MARGIN_SPIN_DEG, 1))
    else:
        max_yaw_deg = YAW_BOUND_NO_SPIN_DEG
    return max_travel_m, max_yaw_deg


def build_plan(route, rpm, *, long_rest=False):
    """Build and validate a complete grounded plan dict for the given route and straight RPM."""
    steps = _build_steps(route, rpm, long_rest=long_rest)
    closure = simulate_plan_closure(steps)
    if not closure['closed']:
        raise ValueError(
            f"route {route!r} did not close: end=({closure['x_m']:.6g}, {closure['y_m']:.6g}, {closure['yaw_deg']:.6g})"
        )
    validated = validate(steps, rpm, max_travel_deg=90.0, grounded=True)
    if len(validated) != len(steps):
        raise ValueError(
            f'route {route!r} triggered unexpected auto-rest insertion ({len(steps)} -> {len(validated)} steps)'
        )
    max_travel_m, max_yaw_deg = _safety_bounds(closure)
    check_ground_plan(validated, max_travel_m)
    return {
        'route': route,
        'rpm': int(rpm),
        'long_rest': bool(long_rest),
        'max_travel_m': max_travel_m,
        'max_yaw_deg': max_yaw_deg,
        'steps': steps,
    }


def default_filename(route, rpm, long_rest=False):
    suffix = '_long_rest' if long_rest else ''
    return f'u_frame_{route}_rpm{int(rpm)}{suffix}.json'


def write_plan(route, rpm, out_path, *, long_rest=False):
    plan = build_plan(route, rpm, long_rest=long_rest)
    parent = os.path.dirname(os.path.abspath(out_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(plan, f, indent=2, ensure_ascii=False)
        f.write('\n')
    return plan, simulate_plan_closure(plan['steps'])


def _cmd_list(args):
    rpm = args.rpm
    for route in ROUTES:
        plan = build_plan(route, rpm, long_rest=args.long_rest)
        c = simulate_plan_closure(plan['steps'])
        print(
            f"{route:15s}  dist={c['total_distance_m']:.2f}m  spin={c['total_spin_deg']:5.1f}deg  "
            f"max_r={c['max_radius_m']:.3f}m  bound={plan['max_travel_m']:.2f}m  "
            f"est@{rpm}rpm={c['estimated_duration_s']:4.1f}s  steps={len(plan['steps']):2d}  "
            f"{ROUTE_DESCRIPTIONS[route]}"
        )


def _cmd_write(args):
    plan, c = write_plan(args.route, args.rpm, args.out, long_rest=args.long_rest)
    print(
        f"wrote {args.out}: route={args.route} rpm={args.rpm} long_rest={args.long_rest} "
        f"steps={len(plan['steps'])} dist={c['total_distance_m']:.2f}m max_r={c['max_radius_m']:.3f}m "
        f"bound={plan['max_travel_m']:.2f}m yaw_bound={plan['max_yaw_deg']:.1f}deg est={c['estimated_duration_s']:.1f}s"
    )


def _cmd_write_all(args):
    os.makedirs(args.dir, exist_ok=True)
    for route in ROUTES:
        out_path = os.path.join(args.dir, default_filename(route, args.rpm, args.long_rest))
        plan, c = write_plan(route, args.rpm, out_path, long_rest=args.long_rest)
        print(
            f"wrote {out_path}: dist={c['total_distance_m']:.2f}m max_r={c['max_radius_m']:.3f}m "
            f"bound={plan['max_travel_m']:.2f}m est={c['estimated_duration_s']:.1f}s"
        )


def build_parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='command', required=True)

    p_list = sub.add_parser('list', help='List available U-frame closed-loop routes')
    p_list.add_argument('--rpm', type=int, choices=RPM_PRESETS, default=100,
                        help='Reference straight RPM for duration estimate (default: 100)')
    p_list.add_argument('--long-rest', action='store_true', help='Use 3.0 s intermediate rests instead of 0.2 s')
    p_list.set_defaults(func=_cmd_list)

    p_write = sub.add_parser('write', help='Generate one route JSON plan')
    p_write.add_argument('route', choices=ROUTES)
    p_write.add_argument('--rpm', type=int, choices=RPM_PRESETS, required=True)
    p_write.add_argument('--long-rest', action='store_true', help='Use 3.0 s intermediate rests instead of 0.2 s')
    p_write.add_argument('--out', required=True, help='Output JSON path')
    p_write.set_defaults(func=_cmd_write)

    p_all = sub.add_parser('write-all', help='Generate all 5 route JSON plans into a directory')
    p_all.add_argument('--rpm', type=int, choices=RPM_PRESETS, required=True)
    p_all.add_argument('--long-rest', action='store_true', help='Use 3.0 s intermediate rests instead of 0.2 s')
    p_all.add_argument('--dir', required=True, help='Output directory')
    p_all.set_defaults(func=_cmd_write_all)

    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.func(args)
    return 0


if __name__ == '__main__':
    sys.exit(main())
