#!/usr/bin/env python3
"""Score the trials of an automatic straight session and propose the next plan.

    python3 tools/linux/auto_loop_report.py <rundir> [--next-plan out.json]

<rundir> is a runlog.py run directory converted with --lidar (and
--lidar-mount-yaw-deg 0 for the ODOM comparison). Offline only.

Score per trial (lower is better), from the two legs (out/back):
  LiDAR |yaw change| [deg] + LiDAR |lateral change| / 20 mm + heading-hold error p95 / 2 [deg]
  + 0.1 x max steer rate std above 8 deg/s (steer hunting penalty).
Wall yaw is independent of ODOM. Lateral change uses ODOM forward displacement to remove
wall slant. The trial is flagged when a corrected LiDAR lateral value is unavailable. The proposal is a transparent rule set, not an optimizer.
"""
import argparse
import json
from pathlib import Path


def trial_rows(rundir):
    rundir = Path(rundir)
    summary = json.loads((rundir / 'summary.json').read_text())
    events = [json.loads(l) for l in (rundir / 'events.jsonl').read_text().splitlines() if l.strip()]
    starts = [e for e in events if e.get('event') == 'auto_trial_start']
    stops = [e for e in events if e.get('event') in ('straight_end',)]
    segs = summary['segments']
    rows = []
    for i, st in enumerate(starts):
        t0 = st.get('t_rel')
        t1 = starts[i + 1]['t_rel'] if i + 1 < len(starts) else float('inf')
        legs = [g for g in segs if t0 is not None and t0 - 0.5 <= g['t0'] < t1]
        row = dict(trial=st['trial'], name=st.get('trial_name'), wheel_rpm=st['wheel_rpm'], leg_m=st['leg_m'],
                   hold=st['hold'], lateral_kp_deg_per_m=st.get('lateral_kp_deg_per_m', 0.0), legs=[], flags=[])
        if len(legs) > 2:
            row['flags'].append('extra_segments')
        for g in legs[:2]:
            lid = (g.get('lidar') or {}).get('wall0')
            body = g.get('body') or {}
            hold = g.get('yaw_hold') or {}
            steer = [u['steer']['rate_std_dps'] for u in g['units'].values()]
            wheels = [u['wheel']['ripple_std_rpm'] for u in g['units'].values()]
            steer_std = max((v or 0 for v in steer), default=0)
            wheel_std = max((v or 0 for v in wheels), default=0)
            metrics_complete = len(steer) == len(wheels) == 3 and all(v is not None for v in steer + wheels)
            leg = dict(t0=g['t0'], dx_mm=body.get('dx_mm'), odom_dyaw_deg=body.get('dyaw_deg'), odom_dy_mm=body.get('dy_mm'),
                       lidar_dyaw_deg=lid and lid.get('dyaw_deg'), lidar_lateral_mm=lid and lid.get('lateral_mm'),
                       lidar_d_range_mm=lid and lid.get('d_range_during_mm'),
                       odom_cross_track_peak_mm=body.get('max_abs_cross_track_mm'),
                       hold_err95_deg=hold.get('error_abs_p95_deg'), hold_at_max=hold.get('at_max_fraction'),
                       steer_rate_std_max=steer_std, wheel_ripple_std_max=wheel_std, drive_metrics_complete=metrics_complete,
                       yaw_rate_peak=body.get('yaw_rate_peak'))
            row['legs'].append(leg)
        if len(row['legs']) < 2:
            row['flags'].append('incomplete')
        score = 0.0
        for leg in row['legs']:
            dyaw = leg['lidar_dyaw_deg'] if leg['lidar_dyaw_deg'] is not None else leg['odom_dyaw_deg']
            dd = leg['lidar_lateral_mm'] if leg['lidar_lateral_mm'] is not None else leg['odom_dy_mm']
            if leg['lidar_dyaw_deg'] is None:
                row['flags'].append('no_lidar_wall')
            elif leg['lidar_lateral_mm'] is None:
                row['flags'].append('odom_lateral')
            score += abs(dyaw or 0) + abs(dd or 0) / 20 + (leg['hold_err95_deg'] or 0) / 2 + 0.1 * max(0, leg['steer_rate_std_max'] - 8)
        row['score'] = round(score, 3) if row['legs'] else None
        rows.append(row)
    return rows, stops


def propose(rows):
    """Rule-based next step from the best complete trial."""
    complete = [r for r in rows if 'incomplete' not in r['flags'] and r['score'] is not None]
    if not complete:
        return None, 'no complete trial'
    best = min(complete, key=lambda r: r['score'])
    h = dict(best['hold'])
    legs = best['legs']
    at_max = max(l['hold_at_max'] or 0 for l in legs)
    err = max(l['hold_err95_deg'] or 0 for l in legs)
    osc = any((l['yaw_rate_peak'] or [0, 0])[1] >= 0.4 and (l['yaw_rate_peak'] or [0])[0] > 0.3 for l in legs)
    steer = max(l['steer_rate_std_max'] for l in legs)
    reasons = []
    if osc or steer > 10:
        h['kp'] = round(h['kp'] * 0.8, 3)
        reasons.append('yaw/steer oscillation -> kp x0.8')
    elif at_max > 0.3 and h['max_ratio'] < 0.2:
        h['max_ratio'] = round(min(0.2, h['max_ratio'] * 1.5), 3)
        reasons.append('correction saturated -> max_ratio up')
    elif err > 1.0:
        h['kp'] = round(min(4.0, h['kp'] * 1.25), 3)
        reasons.append('start transient > 1 deg -> kp x1.25')
    else:
        reasons.append('converged: repeat best for repeatability')
    residual = max(abs(l['lidar_dyaw_deg'] if l['lidar_dyaw_deg'] is not None else (l['odom_dyaw_deg'] or 0)) for l in legs)
    if residual > 0.3 and not osc:
        h['ki'] = round(min(2.0, h['ki'] * 1.3), 3)
        reasons.append('residual yaw > 0.3 deg -> ki x1.3')
    nxt = [dict(name=f'{best["name"]}-repeat', wheel_rpm=best['wheel_rpm'], leg_m=best['leg_m'], hold=best['hold']),
           dict(name=f'{best["name"]}-next', wheel_rpm=best['wheel_rpm'], leg_m=best['leg_m'], hold=h)]
    if best.get('lateral_kp_deg_per_m'):
        for trial in nxt:
            trial['lateral_kp_deg_per_m'] = best['lateral_kp_deg_per_m']
    return dict(dwell_s=3.0, trials=nxt, based_on=best['name']), '; '.join(reasons)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('rundir')
    p.add_argument('--next-plan', help='write the proposed plan JSON here (never overwritten)')
    p.add_argument('--score-only', action='store_true', help='report measurements without heuristic proposals')
    a = p.parse_args(argv)
    rows, stops = trial_rows(a.rundir)
    print(f'{"trial":>5} {"name":<22} {"rpm":>4} {"score":>7}  {"lidar dyaw out/back":>20} {"lateral mm":>13} {"hold err95":>11} {"steer std":>9}  flags')
    for r in rows:
        L = r['legs'] + [{}] * (2 - len(r['legs']))
        f = lambda k, n=2: '/'.join('-' if l.get(k) is None else f'{l[k]:.{n}f}' for l in L)
        print(f'{r["trial"]:>5} {r["name"]:<22} {r["wheel_rpm"]:>4} {r["score"] if r["score"] is not None else "-":>7}  '
              f'{f("lidar_dyaw_deg"):>20} {f("lidar_lateral_mm", 1):>13} {f("hold_err95_deg"):>11} {f("steer_rate_std_max", 1):>9}  {",".join(r["flags"])}')
    print('session end:', [s.get('reason') for s in stops])
    if a.score_only:
        return 0
    plan, why = propose(rows)
    print('proposal:', why)
    if plan:
        print(json.dumps(plan, indent=1))
        if a.next_plan:
            with open(a.next_plan, 'x') as f:
                json.dump(plan, f, indent=1)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
