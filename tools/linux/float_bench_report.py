#!/usr/bin/env python3
"""Per-unit report for a wheels-off-the-ground (floated) Central V2 session; never opens hardware.

Run any Central V2 runner session (e.g. tools/linux/manual_rc_session.sh) with the robot
on stands and all three wheels clear of the floor, then:

    python3 tools/linux/float_bench_report.py .local/manual-rc/<run>/manual.jsonl [--json out.json]

For every unit it reports, by commanded wheel-speed band and direction, only from
steady command windows:
  * tracking   = measured / commanded wheel rpm (median)
  * drive_cmd  = |drive-mode current command| (raw C620 units, median); the no-load
                 drive effort. Compare units in the same band, not absolute values.
  * m1/m2      = |measured C620 current| (raw, median)
plus steering tracking error, wheel rotation induced while only the steering moves
(differential coupling), temperatures and error counters.

ODOM is used only as a check that the robot really was floated: if the body moves while
wheels spin, the report warns that the run was probably on the ground and the no-load
figures are not valid. Raw C620 current is not a calibrated torque.
"""
import argparse
import bisect
import json
import math
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runlog  # noqa: E402
import logio

UNITS = (1, 2, 3)
BANDS = (5, 15, 25, 35, 50, 100, 200, 400, 700, 1000, 1300)
LATENCY_S = 0.05          # compare feedback with the command issued this long before
STEADY_S = 0.30           # the command must have been constant for this long
STEADY_TOL = 0.03         # relative wheel-command change allowed within the steady window
COUPLING_STEER_DPS = 10.0
FLOAT_PATH_M = 0.02       # body travel above this while wheels spin => probably grounded
SPIN_RPM = 5.0
DEFAULT_ALIGNMENT = Path(__file__).resolve().parents[2] / '.local/firmware/config/canable-rc-alignment.json'


def wheel_signs(path):
    """Per-unit sign that turns a wheel command into body-forward travel at the front posture."""
    try:
        data = json.loads(Path(path).read_text())
        signs = {u: int(data['front_wheel_sign'][str(u)]) for u in UNITS}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return signs if all(v in (-1, 1) for v in signs.values()) else None


def _median(values):
    return round(statistics.median(values), 3) if values else None


def _p(values, q):
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1)], 3)


def _wrap(deg):
    return (deg + 180.0) % 360.0 - 180.0


def _band_key(label):
    """'F15-25' / 'm-15-25' -> ('F', 15) / ('m-', 15) for ordering."""
    start = next(i for i, ch in enumerate(label) if ch.isdigit())
    return label[:start], int(label[start:].split('-')[0])


def band_of(rpm):
    rpm = abs(rpm)
    for low, high in zip(BANDS, BANDS[1:]):
        if low <= rpm < high:
            return f'{low}-{high}'
    return None


def load(path):
    state = {u: [] for u in UNITS}
    diag = {u: [] for u in UNITS}
    health = {u: [] for u in UNITS}
    cmd = {u: [] for u in UNITS}
    odom = []
    events = []
    last_t = None
    with logio.open_text(path) as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            t = row.get('t') if isinstance(row.get('t'), (int, float)) else None
            if t is not None:
                last_t = t
            if 'odom_rec' in row:
                rec = row['odom_rec']
                if rec.get('id') == '0x304' and last_t is not None:
                    v = rec['value']
                    if v.get('validity', 0) & 3 == 3:
                        odom.append((rec.get('received_monotonic_s', last_t), v['x_mm'] / 1000, v['y_mm'] / 1000))
            elif 'event' in row:
                events.append(row)
            elif 'tx_id' in row and t is not None:
                decoded = runlog.decode_tx(int(row['tx_id'], 16), bytes.fromhex(row['data']))
                if decoded and decoded[0].endswith('_cmd'):
                    cmd[int(decoded[0][1])].append((t, decoded[1]))
            elif 'id' in row and 'data' in row and t is not None:
                decoded = runlog.decode_rx(int(row['id'], 16), bytes.fromhex(row['data']))
                if not decoded:
                    continue
                name, values = decoded
                unit = int(name[1])
                {'state': state, 'diag': diag, 'health': health}[name.split('_', 1)[1]][unit].append((t, values))
    return state, diag, health, cmd, odom, events


class Series:
    def __init__(self, rows):
        self.rows = rows
        self.times = [r[0] for r in rows]

    def at(self, t):
        i = bisect.bisect_right(self.times, t) - 1
        return self.rows[i][1] if i >= 0 else None

    def window(self, a, b):
        i, j = bisect.bisect_left(self.times, a), bisect.bisect_right(self.times, b)
        return [r[1] for r in self.rows[i:j]]


def analyze(path, signs=None):
    """signs: body-forward wheel sign per unit; band keys are F/B (body direction) when given,
    otherwise m+/m- (raw motor command sign, not comparable across units)."""
    state, diag, health, cmd, odom, events = load(path)
    units = {}
    any_spin = []
    for u in UNITS:
        c, d = Series(cmd[u]), Series(diag[u])
        bands = {}
        steer_err, steer_err_moving, coupling = [], [], []
        for t, s in state[u]:
            now = c.at(t - LATENCY_S)
            if now is None or s['wheel_rpm'] is None or s['steer_deg'] is None:
                continue
            if abs(s['wheel_rpm']) >= SPIN_RPM:
                any_spin.append(t)
            err = abs(_wrap(s['steer_deg'] - now['steer_deg']))
            steer_err.append(err)
            if abs(now['steer_rate_dps']) > COUPLING_STEER_DPS:
                steer_err_moving.append(err)
                if abs(now['wheel_rpm']) < 0.5:
                    coupling.append(abs(s['wheel_rpm']))
            wheel = now['wheel_rpm']
            key = band_of(wheel)
            if key is None:
                continue
            if c.times[0] > t - LATENCY_S - STEADY_S:
                continue                  # the steady window must be fully covered by the log
            history = c.window(t - LATENCY_S - STEADY_S, t - LATENCY_S)
            if not history or any(abs(h['wheel_rpm'] - wheel) > STEADY_TOL * abs(wheel) for h in history):
                continue
            forward = wheel * (signs[u] if signs else 1) > 0
            label = ('F' if forward else 'B') if signs else ('m+' if forward else 'm-')
            entry = bands.setdefault(label + key, dict(track=[], drive=[], m1=[], m2=[]))
            entry['track'].append(s['wheel_rpm'] / wheel)
            dg = d.at(t)
            if dg is not None:
                if dg['drive_mode_cmd_raw'] is not None:
                    entry['drive'].append(abs(dg['drive_mode_cmd_raw']))
                if dg['m1_current_raw'] is not None:
                    entry['m1'].append(abs(dg['m1_current_raw']))
                if dg['m2_current_raw'] is not None:
                    entry['m2'].append(abs(dg['m2_current_raw']))
        temps = [r[1]['temp_c'] for r in diag[u] if r[1]['temp_c'] is not None]
        periods = [r[1]['period_us'] for r in diag[u] if r[1]['period_us'] is not None]
        errors = sum(1 for r in state[u] if r[1]['errors'])
        busoff = max((max(r[1]['central_busoff'], r[1]['c620_busoff']) for r in health[u]), default=0)
        units[u] = dict(
            bands={k: dict(n=len(v['track']), tracking=_median(v['track']), drive_cmd=_median(v['drive']),
                           m1=_median(v['m1']), m2=_median(v['m2']))
                   for k, v in sorted(bands.items(), key=lambda kv: _band_key(kv[0]))},
            steer_error_deg=dict(p50=_median(steer_err), p95=_p(steer_err, .95), max=_p(steer_err, 1.0),
                                 moving_p95=_p(steer_err_moving, .95)),
            coupling_rpm=dict(n=len(coupling), p95=_p(coupling, .95), max=_p(coupling, 1.0)),
            temp_c_max=max(temps) if temps else None,
            period_us_max=max(periods) if periods else None,
            state_rows_with_errors=errors,
            busoff_max=busoff,
        )
    # Relative no-load effort: each unit / median of the three in the same band.
    shared = set.intersection(*(set(units[u]['bands']) for u in UNITS)) if all(units[u]['bands'] for u in UNITS) else set()
    relative = {}
    for key in sorted(shared):
        values = {u: units[u]['bands'][key]['drive_cmd'] for u in UNITS}
        if all(v for v in values.values()):
            mid = statistics.median(values.values())
            relative[key] = {u: round(values[u] / mid, 2) for u in UNITS}
    floated = None
    if odom and any_spin:
        spin_start, spin_end = min(any_spin), max(any_spin)
        moving = [p for p in odom if spin_start <= p[0] <= spin_end]
        path_m = sum(math.hypot(b[1] - a[1], b[2] - a[2]) for a, b in zip(moving, moving[1:]))
        floated = dict(body_path_m=round(path_m, 4), ok=path_m <= FLOAT_PATH_M)
    reasons = [e.get('reason') for e in events if e.get('reason')]
    return dict(log=str(path), direction_labels='body' if signs else 'motor', units=units, relative_drive_cmd=relative, floated_check=floated,
                end_reason=reasons[-1] if reasons else None)


def print_report(result, out=sys.stdout):
    f = result['floated_check']
    if f is None:
        print('WARNING: no ODOM or no wheel spin; floated state not verified', file=out)
    elif not f['ok']:
        print(f"WARNING: body moved {f['body_path_m'] * 1000:.0f} mm while wheels spun; "
              'probably on the ground, no-load figures are not valid', file=out)
    else:
        print(f"floated check OK: body moved {f['body_path_m'] * 1000:.1f} mm while wheels spun", file=out)
    print(f"end: {result['end_reason']}", file=out)
    keys = sorted({k for u in UNITS for k in result['units'][u]['bands']}, key=_band_key)
    if result['direction_labels'] != 'body':
        print('WARNING: alignment signs unavailable; bands use raw motor sign and are not comparable across units',
              file=out)
    print('\nband[rpm]  ' + ''.join(f'| ID{u} n  track  drive  m1    m2    ' for u in UNITS) + '| drive ratio', file=out)
    for k in keys:
        line = f'{k:10s} '
        for u in UNITS:
            b = result['units'][u]['bands'].get(k)
            line += (f"| {b['n']:4d} {b['tracking'] or 0:5.2f} {b['drive_cmd'] or 0:6.0f} {b['m1'] or 0:5.0f} {b['m2'] or 0:5.0f} "
                     if b else '|    -                             ')
        rel = result['relative_drive_cmd'].get(k)
        line += '| ' + (' '.join(f'{rel[u]:.2f}' for u in UNITS) if rel else '-')
        print(line, file=out)
    print('', file=out)
    for u in UNITS:
        r = result['units'][u]
        s, c = r['steer_error_deg'], r['coupling_rpm']
        print(f"ID{u}: steer err p50 {s['p50']} p95 {s['p95']} max {s['max']} (moving p95 {s['moving_p95']}) deg | "
              f"coupling n {c['n']} p95 {c['p95']} max {c['max']} rpm | temp max {r['temp_c_max']} C | "
              f"period max {r['period_us_max']} us | error rows {r['state_rows_with_errors']} | busoff {r['busoff_max']}",
              file=out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('log', help='runner JSONL (manual.jsonl / drive.jsonl)')
    p.add_argument('--json', help='write the full result here (never overwritten)')
    p.add_argument('--alignment', default=str(DEFAULT_ALIGNMENT),
                   help='runner alignment JSON with front_wheel_sign (same default as canable_rc.py)')
    a = p.parse_args(argv)
    result = analyze(a.log, wheel_signs(a.alignment))
    print_report(result)
    if a.json:
        with open(a.json, 'x') as out:
            json.dump(result, out, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
