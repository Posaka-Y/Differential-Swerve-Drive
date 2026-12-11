#!/usr/bin/env python3
"""Straight-leg odometry trust test (e.g. 1 m legs) from logged ODOM records.

Input: JSONL with `odom_rec` lines (odom_capture.py, or canable_rc.py with
--odom-feedback). Uses ODOM_STATE 0x304 (F405 fused pose) and the raw wheel
counts 0x344 (J4/J5/J6) on the node's capture clock.

Endpoint rule, fixed before looking at any data (the 2026-11-18 600 mm check
post-selected its dwell intervals):
  * STILL window = every wheel count stays within +-STILL_COUNTS of the
    window's first sample for >= STILL_S seconds (counts are 50 Hz).
  * The endpoint of a window = median of the valid poses captured inside it,
    trimmed by EDGE_S at both ends.
  * A leg = motion between two consecutive STILL windows. Legs shorter than
    MIN_LEG_MM (operator nudges at the mark) are merged into the previous leg.
Displacement is expressed in the leg's start body frame (+X forward, +Y left).
A wheel-only estimate is integrated from the raw counts with the nominal
geometry (doc/control/ODOMETRY_GEOMETRY.md) for comparison with the fused pose.

The reference is the physical distance: --reference-mm (planned, e.g. 1000) or
--measured-mm per leg (tape after each leg). Result is a trust test of this
run, not a calibration; no correction factor is applied anywhere.
"""
import argparse
import json
import math
import statistics
from pathlib import Path
import logio

STILL_COUNTS = 2
STILL_S = 2.0
EDGE_S = 0.2
MIN_LEG_MM = 300.0

MM_PER_COUNT = math.pi * 58.0 / 8192.0
TRACK_MM = 160.0       # J6 left / J5 right spacing
LATERAL_X_MM = 200.0   # J4 transverse wheel ahead of the body centre


def load(path):
    """-> (pose list, counts list) of the single ODOM generation in the log."""
    poses, counts, gens = [], [], set()
    for line in logio.read_text(path).splitlines():
        if '"odom_rec"' not in line:
            continue
        r = json.loads(line)['odom_rec']
        gen = (r['boot'], r['frame_epoch'], r['config_revision'])
        t = r['capture_us'] / 1e6
        if r['id'] == '0x304':
            gens.add(gen)
            v = r['value']
            if v['validity'] & 0x7 == 0x7:   # x, y, yaw valid
                poses.append((t, v['x_mm'], v['y_mm'], v['yaw_deg']))
        elif r['id'] == '0x344':
            gens.add(gen)
            counts.append((t, tuple(r['value']['counts'])))
    if len(gens) != 1:
        raise SystemExit(f'expected one ODOM generation (boot/epoch/config) in the log, found {sorted(gens)}; split the run')
    poses.sort()
    counts.sort()
    return poses, counts, gens.pop()


def still_windows(counts, still_counts=STILL_COUNTS, still_s=STILL_S):
    windows, i = [], 0
    while i < len(counts):
        t0, c0 = counts[i]
        j = i
        while j + 1 < len(counts) and all(abs(a - b) <= still_counts for a, b in zip(counts[j + 1][1], c0)):
            j += 1
        if counts[j][0] - t0 >= still_s:
            windows.append((t0, counts[j][0]))
            i = j + 1
        else:
            i += 1
    return windows


def wheel_only(counts):
    """Integrate raw counts (J4,J5,J6) -> list of (t, x, y, yaw_rad) with the nominal geometry."""
    out = [(counts[0][0], 0.0, 0.0, 0.0)]
    x = y = yaw = 0.0
    for (_, a), (t, b) in zip(counts, counts[1:]):
        d4, d5, d6 = ((bb - aa) * MM_PER_COUNT for aa, bb in zip(a, b))
        left, right, trans = d6, -d5, -d4
        dyaw = (right - left) / TRACK_MM
        dx = (left + right) / 2.0
        dy = trans - LATERAL_X_MM * dyaw
        mid = yaw + dyaw / 2.0           # midpoint rule over one 20 ms step
        x += dx * math.cos(mid) - dy * math.sin(mid)
        y += dx * math.sin(mid) + dy * math.cos(mid)
        yaw += dyaw
        out.append((t, x, y, yaw))
    return out


def endpoint(samples, window, yaw_index, yaw_scale):
    lo, hi = window[0] + EDGE_S, window[1] - EDGE_S
    inside = [s for s in samples if lo <= s[0] <= hi]
    if not inside:
        return None
    return (statistics.median(s[1] for s in inside), statistics.median(s[2] for s in inside),
            statistics.median(s[yaw_index] for s in inside) * yaw_scale)


def displacement(a, b):
    """b relative to a in a's body frame; yaw in deg."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    c, s = math.cos(math.radians(a[2])), math.sin(math.radians(a[2]))
    return dict(dx_mm=c * dx + s * dy, dy_mm=-s * dx + c * dy, norm_mm=math.hypot(dx, dy),
                dyaw_deg=(b[2] - a[2] + 180.0) % 360.0 - 180.0)


def analyze(path, reference_mm=None, measured_mm=None, min_leg_mm=MIN_LEG_MM):
    poses, counts, gen = load(path)
    if len(counts) < 2 or not poses:
        raise SystemExit('log has no usable pose/count records')
    windows = still_windows(counts)
    wheel = wheel_only(counts)
    ends = []
    for w in windows:
        fused = endpoint(poses, w, 3, 1.0)
        wh = endpoint(wheel, w, 3, 180.0 / math.pi)
        if fused is not None and wh is not None:
            ends.append(dict(window_s=[round(w[0], 3), round(w[1], 3)], fused=fused, wheel=wh))
    # Legs between consecutive still windows; merge nudges into the previous leg.
    legs = []
    for a, b in zip(ends, ends[1:]):
        if legs and displacement(a['fused'], b['fused'])['norm_mm'] < min_leg_mm:
            legs[-1]['end'] = b
            legs[-1]['merged_nudges'] += 1
            continue
        legs.append(dict(start=a, end=b, merged_nudges=0))
    if legs and displacement(legs[0]['start']['fused'], legs[0]['end']['fused'])['norm_mm'] < min_leg_mm:
        legs.pop(0)   # a leading nudge before the first real leg
    rows = []
    for i, leg in enumerate(legs):
        f = displacement(leg['start']['fused'], leg['end']['fused'])
        w = displacement(leg['start']['wheel'], leg['end']['wheel'])
        ref = None
        if measured_mm is not None:
            ref = measured_mm[i] if i < len(measured_mm) else None
        elif reference_mm is not None:
            ref = reference_mm
        row = dict(leg=i + 1, start_window_s=leg['start']['window_s'], end_window_s=leg['end']['window_s'],
                   merged_nudges=leg['merged_nudges'],
                   fused={k: round(v, 2) for k, v in f.items()}, wheel_only={k: round(v, 2) for k, v in w.items()},
                   reference_mm=ref)
        if ref:
            row['fused_error_mm'] = round(f['norm_mm'] - ref, 2)
            row['fused_error_pct'] = round(100 * (f['norm_mm'] - ref) / ref, 3)
            row['wheel_error_mm'] = round(w['norm_mm'] - ref, 2)
        # Straightness: how far the estimated path bulged from the start->end line (+ = left).
        row['fused_max_path_deviation_mm'] = round(path_deviation(poses, leg['start']['window_s'][1], leg['end']['window_s'][0], leg['start']['fused'], leg['end']['fused']), 2)
        rows.append(row)
    summary = dict(source=str(path), generation=dict(boot=gen[0], frame_epoch=gen[1], config_revision=gen[2]),
                   rule=dict(still_counts=STILL_COUNTS, still_s=STILL_S, edge_s=EDGE_S, min_leg_mm=min_leg_mm,
                             wheel_geometry=dict(mm_per_count=MM_PER_COUNT, track_mm=TRACK_MM, lateral_x_mm=LATERAL_X_MM)),
                   still_windows=len(windows), legs=rows,
                   status='trust test of this run against the given reference; not a calibration, no factor applied')
    errs = [r['fused_error_mm'] for r in rows if 'fused_error_mm' in r]
    if errs:
        pct = [r['fused_error_pct'] for r in rows if 'fused_error_pct' in r]
        summary['fused_stats'] = dict(n=len(errs), mean_error_mm=round(statistics.mean(errs), 2),
                                      sd_mm=round(statistics.stdev(errs), 2) if len(errs) > 1 else None,
                                      max_abs_error_mm=round(max(abs(e) for e in errs), 2),
                                      mean_error_pct=round(statistics.mean(pct), 3),
                                      mean_abs_dyaw_deg=round(statistics.mean(abs(r['fused']['dyaw_deg']) for r in rows), 3),
                                      max_abs_path_deviation_mm=round(max(abs(r['fused_max_path_deviation_mm']) for r in rows), 2))
        werr = [r['wheel_error_mm'] for r in rows]
        summary['wheel_only_stats'] = dict(mean_error_mm=round(statistics.mean(werr), 2),
                                           max_abs_error_mm=round(max(abs(e) for e in werr), 2))
    if len(ends) >= 2:
        # Return-to-start error: first still endpoint vs last (meaningful for out-and-back runs).
        summary['closure'] = dict(fused={k: round(v, 2) for k, v in displacement(ends[0]['fused'], ends[-1]['fused']).items()},
                                  wheel_only={k: round(v, 2) for k, v in displacement(ends[0]['wheel'], ends[-1]['wheel']).items()})
    return summary


def path_deviation(poses, t0, t1, a, b):
    """Max signed distance (+ = left) of the fused path between t0..t1 from the straight line a->b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    if n < 1e-6:
        return 0.0
    worst = 0.0
    for t, x, y, _ in poses:
        if t0 <= t <= t1:
            d = (dx * (y - a[1]) - dy * (x - a[0])) / n
            if abs(d) > abs(worst):
                worst = d
    return worst


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('log')
    g = p.add_mutually_exclusive_group()
    g.add_argument('--reference-mm', type=float, help='same physical distance for every leg')
    g.add_argument('--measured-mm', type=float, nargs='+', help='tape-measured distance per leg, in order')
    p.add_argument('--min-leg-mm', type=float, default=MIN_LEG_MM)
    p.add_argument('--output', help='summary JSON (never overwritten)')
    a = p.parse_args(argv)
    summary = analyze(a.log, a.reference_mm, a.measured_mm, a.min_leg_mm)
    text = json.dumps(summary, indent=2, ensure_ascii=False)
    if a.output:
        Path(a.output).parent.mkdir(parents=True, exist_ok=True)
        with open(a.output, 'x') as f:
            f.write(text + '\n')
    print(text)
    for r in summary['legs']:
        print(f"leg{r['leg']}: fused {r['fused']['norm_mm']:.1f}mm (dx {r['fused']['dx_mm']:.1f}, dy {r['fused']['dy_mm']:.1f}, "
              f"dyaw {r['fused']['dyaw_deg']:.2f}deg) wheel {r['wheel_only']['norm_mm']:.1f}mm"
              + (f"  ref {r['reference_mm']:.0f} err {r['fused_error_mm']:+.1f}mm ({r['fused_error_pct']:+.2f}%)" if r.get('reference_mm') else ''))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
