#!/usr/bin/env python3
"""Run directories for identification and AI analysis (docs/software/RUN_LOG_FORMAT.md).

  runlog.py convert <runner.jsonl> --out .local/runs/<name> [--alignment file] [--note text]
  runlog.py summary <rundir>              (re)build summary.json
  runlog.py query <rundir> <channel> [--cols a,b] [--t0 s] [--t1 s] [--max-rows N] [--agg]

Offline only: never opens hardware. Pure standard library (no numpy).
"""
import argparse
import bisect
import csv
import gzip
import hashlib
import io
import json
import math
import shutil
import statistics
import struct
import subprocess
import sys
from pathlib import Path

FORMAT = 'dsd-runlog/1'
STATE = struct.Struct('<QQQIIIiiiiiHHI')        # central_boot, epoch, node_boot, seq, applied, time_us, ...
TRAJECTORY = struct.Struct('<QQIIiiiiiI')        # central_boot, epoch, seq, duration_us, angle, rate, accel, wheel, wheel_accel, 0
INT32_MIN = -2 ** 31
CURRENT_LIMIT_RAW = 4000

CHANNEL_COLUMNS = {
    'state': ['t', 't_host', 't_node_s', 'seq', 'applied_seq', 'steer_deg', 'steer_rate_dps', 'wheel_rpm',
              'm1_rpm', 'm2_rpm', 'flags', 'validity', 'errors'],
    'diag': ['t', 't_host', 't_node_s', 'seq', 'steer_mode_cmd_raw', 'drive_mode_cmd_raw', 'm1_current_raw',
             'm2_current_raw', 'steer_integral_raw', 'drive_integral_raw', 'temp_c', 'amt_age_ms', 'm1_age_ms',
             'm2_age_ms', 'period_us', 'flags'],
    'health': ['t', 't_host', 'central_tec', 'central_rec', 'c620_tec', 'c620_rec', 'central_busoff', 'c620_busoff',
               'central_tec_max', 'flags'],
    'cmd': ['t', 't_host', 'seq', 'duration_us', 'steer_deg', 'steer_rate_dps', 'steer_accel_dps2', 'wheel_rpm',
            'wheel_accel_rpm_s'],
    'commit': ['t', 't_host', 'seq'],
    'odom_pose': ['t', 't_host', 't_capture_s', 'boot', 'epoch', 'config', 'seq', 'x_mm', 'y_mm', 'yaw_deg', 'vx_mps',
                  'vy_mps', 'yaw_rate_dps', 'flags', 'validity'],
    'odom_imu': ['t', 't_host', 't_capture_s', 'seq', 'gx_dps', 'gy_dps', 'gz_dps', 'ax_mps2', 'ay_mps2', 'az_mps2',
                 'temp_c', 'validity'],
    'odom_counts': ['t', 't_host', 't_capture_s', 'seq', 'j4', 'j5', 'j6'],
    'odom_quality': ['t', 't_host', 't_capture_s', 'seq', 'flags', 'max_dt_us', 'rejected', 'residual_dps', 'bias_dps',
                     'stationary_samples'],
    'odom_health': ['t', 't_host', 't_capture_s', 'seq', 'status', 'errors', 'temp_c', 'dropped'],
    'input': ['t', 't_host', 'lx', 'rx', 'ry', 'deadman', 'mode', 'pending'],
    'yaw_fb': ['t', 't_host', 'hold_active', 'hold_target_deg', 'hold_error_deg', 'hold_rate_rad_s', 'travel_ref_rpm',
               'applied_yaw_rpm', 'hold_ff_ratio', 'spin_active', 'spin_reference_rpm', 'spin_applied_rpm', 'spin_measured_rpm', 'sign',
               'sign_failed', 'hold_disabled', 'lateral_steer_deg', 'course_yaw_deg', 'course_yaw_bias_deg',
               'course_lateral_m', 'course_lateral_bias_m', 'course_wall_scan_t', 'course_wall_rejection'],
}


def channel_kind(name):
    return name.split('_', 1)[1] if name[0] == 'u' and name[1].isdigit() else name


def _i(v):
    return None if v == INT32_MIN else v


def _scaled(v, k):
    return None if v == INT32_MIN else v / k


def decode_rx(ident, d):
    """-> (channel, row dict without t) or None."""
    u = ident - 0x2B0
    if 1 <= u <= 3 and len(d) == 64:
        v = STATE.unpack(d)
        return f'u{u}_state', dict(t_node_s=v[5] / 1e6, seq=v[3], applied_seq=v[4], steer_deg=_scaled(v[6], 1000),
                                   steer_rate_dps=_scaled(v[7], 1000), wheel_rpm=_scaled(v[8], 1000),
                                   m1_rpm=_scaled(v[9], 1000), m2_rpm=_scaled(v[10], 1000), flags=v[11],
                                   validity=v[12], errors=v[13])
    u = ident - 0x2D0
    if 1 <= u <= 3 and len(d) == 64:
        steer, drive, c1, c2, si, di = struct.unpack_from('<hhHHhh', d, 32)
        cur = lambda c: None if c == 0x8000 else struct.unpack('<h', struct.pack('<H', c))[0]
        age = lambda off: (lambda x: None if x == 65535 else x / 1000)(struct.unpack_from('<H', d, off)[0])
        flags = struct.unpack_from('<I', d, 60)[0]
        return f'u{u}_diag', dict(t_node_s=struct.unpack_from('<I', d, 28)[0] / 1e6, seq=struct.unpack_from('<I', d, 24)[0],
                                  steer_mode_cmd_raw=steer, drive_mode_cmd_raw=drive, m1_current_raw=cur(c1),
                                  m2_current_raw=cur(c2), steer_integral_raw=si, drive_integral_raw=di if flags & 32 else None,
                                  temp_c=None if d[46] == 255 else d[46], amt_age_ms=age(50), m1_age_ms=age(52),
                                  m2_age_ms=age(54), period_us=(lambda x: None if x == 65535 else x)(struct.unpack_from('<H', d, 56)[0]),
                                  flags=flags)
    u = ident - 0x2E0
    if 1 <= u <= 3 and len(d) == 8:
        return f'u{u}_health', dict(central_tec=d[0], central_rec=d[1], c620_tec=d[2], c620_rec=d[3],
                                    central_busoff=d[4], c620_busoff=d[5], central_tec_max=d[6], flags=d[7])
    return None


def decode_tx(ident, d):
    u = ident - 0x230
    if 1 <= u <= 3 and len(d) == 48:
        v = TRAJECTORY.unpack(d)
        return f'u{u}_cmd', dict(seq=v[2], duration_us=v[3], steer_deg=v[4] / 1000, steer_rate_dps=v[5] / 1000,
                                 steer_accel_dps2=v[6] / 1000, wheel_rpm=v[7] / 1000, wheel_accel_rpm_s=v[8] / 1000)
    if ident == 0x21 and len(d) == 24:
        return 'commit', dict(seq=struct.unpack_from('<I', d, 16)[0])
    return None


def decode_odom(rec):
    v = rec['value']
    base = dict(t_capture_s=rec['capture_us'] / 1e6, seq=rec['sequence'])
    rid = rec['id']
    if rid == '0x304':
        return 'odom_pose', dict(base, boot=rec['boot'], epoch=rec['frame_epoch'], config=rec['config_revision'],
                                 x_mm=v['x_mm'], y_mm=v['y_mm'], yaw_deg=v['yaw_deg'], vx_mps=v['vx_mps'],
                                 vy_mps=v['vy_mps'], yaw_rate_dps=v['yaw_degps'], flags=v['flags'], validity=v['validity'])
    if rid == '0x314':
        g, a = v['gyro_degps'], v['accel_mps2']
        return 'odom_imu', dict(base, gx_dps=g[0], gy_dps=g[1], gz_dps=g[2], ax_mps2=a[0], ay_mps2=a[1], az_mps2=a[2],
                                temp_c=v['temperature_c'], validity=v['validity'])
    if rid == '0x344':
        c = v['counts']
        return 'odom_counts', dict(base, j4=c[0], j5=c[1], j6=c[2])
    if rid == '0x354':
        return 'odom_quality', dict(base, flags=v['flags'], max_dt_us=v['max_dt_us'], rejected=v['rejected'],
                                    residual_dps=v['residual_degps'], bias_dps=v['bias_degps'],
                                    stationary_samples=v['stationary_samples'])
    if rid == '0x324':
        return 'odom_health', dict(base, status=v['status'], errors=v['errors'], temp_c=v['temperature_c'],
                                   dropped=v['dropped'])
    return None


def decode_line(row):
    """Runner bookkeeping lines -> (channel, row) / ('event', row) / None."""
    if 'event' in row:
        return 'event', row
    if 'input' in row:
        i = row['input']
        return 'input', dict(lx=i.get('lx'), rx=i.get('rx'), ry=i.get('ry'), deadman=int(bool(i.get('deadman'))),
                             mode=row.get('mode'), pending=row.get('pending'))
    if 'yaw' in row or 'hold' in row:
        h, s, y = row.get('hold') or {}, row.get('spin') or {}, row.get('yaw') or {}
        return 'yaw_fb', dict(hold_active=int(bool(h.get('active'))) if h else None, hold_target_deg=h.get('target_deg'),
                              hold_error_deg=h.get('error_deg'), hold_rate_rad_s=h.get('rate_rad_s'),
                              travel_ref_rpm=h.get('reference_rpm'), applied_yaw_rpm=h.get('applied_yaw_rpm'),
                              hold_ff_ratio=h.get('ff_ratio'),
                              spin_active=int(bool(s.get('active'))) if s else None,
                              spin_reference_rpm=s.get('reference_rpm'), spin_applied_rpm=s.get('applied_rpm'),
                              spin_measured_rpm=s.get('measured_rpm'), sign=y.get('effective_sign', y.get('sign')),
                              sign_failed=int(bool(y.get('sign_failed'))) if y else None,
                              hold_disabled=int(bool(y.get('hold_disabled'))) if y else None,
                              **{key: h.get(key) for key in (
                                  'lateral_steer_deg', 'course_yaw_deg', 'course_yaw_bias_deg',
                                  'course_lateral_m', 'course_lateral_bias_m', 'course_wall_scan_t',
                                  'course_wall_rejection')})
    return None


def _git_commit():
    try:
        return subprocess.check_output(['git', 'rev-parse', '--short', 'HEAD'], cwd=Path(__file__).parent,
                                       text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return None


def _alignment(path):
    if not path:
        return None
    sys.path.insert(0, str(Path(__file__).parent))
    data = json.loads(Path(path).read_text())
    from canable_rc import front_posture   # same validation as the runner
    front, sign = front_posture(data)
    return dict(source=str(path), front_local_deg=front, wheel_sign=sign)


def convert(src, out, alignment=None, notes=None, lidar=None, lidar_mount_yaw_deg=None):
    src, out = Path(src), Path(out)
    if out.exists():
        raise SystemExit(f'{out} exists; run directories are never overwritten')
    rows = {}
    events = []
    unknown = {}
    errors = {}
    t0 = None
    digest = hashlib.sha256()
    n_lines = 0
    last_runner_t = None
    odom_clock = {'log_order': 0}
    align = _alignment(alignment)
    with src.open('rb') as f:
        for raw in f:
            digest.update(raw)
            n_lines += 1
            try:
                row = json.loads(raw)
            except ValueError:
                errors['json'] = errors.get('json', 0) + 1
                continue
            t_host = row.get('t')
            if 'odom_rec' in row:
                # OdomFeed's host_s may be on another clock (Central V2 path: relative).
                # Use it only if it agrees with the runner clock, else the time of the
                # last runner line written before it (log order; within one cycle).
                h = row['odom_rec'].get('received_monotonic_s', row['odom_rec'].get('host_s'))
                if isinstance(h, (int, float)) and last_runner_t is not None and abs(h - last_runner_t) < 1.0:
                    t_host = h
                else:
                    t_host = last_runner_t
                    odom_clock['log_order'] += 1
            elif isinstance(t_host, (int, float)):
                last_runner_t = t_host
            decoded = None
            try:
                if 'data' in row and ('id' in row or 'tx_id' in row):
                    ident = int(row.get('id', row.get('tx_id')), 16)
                    d = bytes.fromhex(row['data'])
                    decoded = (decode_rx if 'id' in row else decode_tx)(ident, d)
                    if decoded is None:
                        key = ('rx ' if 'id' in row else 'tx ') + hex(ident)
                        unknown[key] = unknown.get(key, 0) + 1
                elif 'odom_rec' in row:
                    decoded = decode_odom(row['odom_rec'])
                    if decoded is None:
                        unknown['odom ' + row['odom_rec']['id']] = unknown.get('odom ' + row['odom_rec']['id'], 0) + 1
                else:
                    decoded = decode_line(row)
            except (struct.error, KeyError, ValueError, TypeError):
                errors['decode'] = errors.get('decode', 0) + 1
                continue
            if decoded is None:
                continue
            ch, values = decoded
            if ch == 'event':
                events.append(values)
                continue
            if not isinstance(t_host, (int, float)):
                errors['no_time'] = errors.get('no_time', 0) + 1
                continue
            if 'odom_rec' not in row:
                t0 = t_host if t0 is None else min(t0, t_host)
            rows.setdefault(ch, []).append((t_host, values))
    if t0 is None:
        t0 = min((r[0][0] for r in rows.values() if r), default=0.0)
    out.mkdir(parents=True)
    (out / 'signals').mkdir()
    with src.open('rb') as f, gzip.open(out / 'raw.jsonl.gz', 'wb') as g:
        shutil.copyfileobj(f, g)
    channels = {}
    for ch, items in sorted(rows.items()):
        items.sort(key=lambda r: r[0])
        cols = list(CHANNEL_COLUMNS[channel_kind(ch)])
        unit = int(ch[1]) if ch[0] == 'u' and ch[1].isdigit() else None
        body = align is not None and unit is not None and channel_kind(ch) in ('state', 'cmd')
        if body:
            cols += ['steer_body_deg', 'wheel_body_rpm']
        with gzip.open(out / 'signals' / f'{ch}.csv.gz', 'wt', newline='') as g:
            w = csv.writer(g)
            w.writerow(cols)
            for t_host, v in items:
                v = dict(v, t=round(t_host - t0, 6), t_host=t_host)
                if body:
                    v['steer_body_deg'] = None if v['steer_deg'] is None else v['steer_deg'] - align['front_local_deg'][unit - 1]
                    v['wheel_body_rpm'] = None if v['wheel_rpm'] is None else v['wheel_rpm'] * align['wheel_sign'][unit - 1]
                w.writerow(['' if v.get(c) is None else v.get(c) for c in cols])
        ts = [t for t, _ in items]
        dts = [b - a for a, b in zip(ts, ts[1:]) if b > a]
        med = statistics.median(dts) if dts else None
        channels[ch] = dict(rows=len(items), columns=cols, median_interval_s=med,
                            rate_hz=round(1 / med, 2) if med else None,
                            nyquist_hz=round(0.5 / med, 2) if med else None,
                            max_gap_s=round(max(dts), 4) if dts else None)
    with (out / 'events.jsonl').open('w') as f:
        for e in events:
            e = dict(e)
            if isinstance(e.get('t'), (int, float)):
                e['t_rel'] = round(e['t'] - t0, 6)
            f.write(json.dumps(e, ensure_ascii=False) + '\n')
    manifest = dict(format=FORMAT, source=dict(path=str(src), sha256=digest.hexdigest(), lines=n_lines),
                    converter_git=_git_commit(), t0_host=t0, alignment=align, notes=notes or [],
                    channels=channels, unknown_frames=unknown, decode_errors=errors,
                    clocks='t = host monotonic - t0 (receive/send time). t_node_s: drive unit clock. '
                           't_capture_s: ODOM node clock. No cross-clock offset is estimated.',
                    odom_time_from_log_order=odom_clock['log_order'])
    if lidar:
        manifest['lidar'] = _convert_lidar(Path(lidar), out, t0, channels)
        manifest['lidar']['mount_yaw_deg'] = lidar_mount_yaw_deg
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + '\n')
    summarize(out)
    return out


LIDAR_FIELDS = ('d_m', 'normal_deg', 'rms_m', 'n', 'length_m', 's_min_m', 's_max_m')


def _convert_lidar(src, out, t0, channels):
    """lidar_wall_capture.py JSONL -> lidar_raw.jsonl.gz + signals/lidar_walls.csv.gz."""
    meta, rows, names = None, [], []
    with src.open() as f:
        for line in f:
            r = json.loads(line)
            if r.get('event') == 'lidar_start':
                meta = r
                names = [w['name'] for w in r.get('seeds', [])]
            elif 'walls' in r:
                rows.append(r)
    with src.open('rb') as f, gzip.open(out / 'lidar_raw.jsonl.gz', 'wb') as g:
        shutil.copyfileobj(f, g)
    cols = ['t', 't_host', 'stamp'] + [f'{w}_{k}' for w in names for k in LIDAR_FIELDS]
    with gzip.open(out / 'signals' / 'lidar_walls.csv.gz', 'wt', newline='') as g:
        w = csv.writer(g)
        w.writerow(cols)
        for r in rows:
            vals = [round(r['t'] - t0, 6), r['t'], r.get('stamp')]
            for name in names:
                fit = r['walls'].get(name) or {}
                vals += ['' if fit.get(k) is None else fit[k] for k in LIDAR_FIELDS]
            w.writerow(vals)
    ts = [r['t'] for r in rows]
    dts = [b - a for a, b in zip(ts, ts[1:]) if b > a]
    med = statistics.median(dts) if dts else None
    channels['lidar_walls'] = dict(rows=len(rows), columns=cols, median_interval_s=med,
                                   rate_hz=round(1 / med, 2) if med else None, nyquist_hz=round(0.5 / med, 2) if med else None,
                                   max_gap_s=round(max(dts), 4) if dts else None)
    return dict(source=str(src), walls=names, seeds=(meta or {}).get('seeds'), frame=(meta or {}).get('frame'),
                tracked_fraction={n: round(sum(1 for r in rows if r['walls'].get(n)) / len(rows), 3) if rows else None
                                  for n in names})


def _window_median(d, col, t0, t1):
    v = [x for t, x in zip(d['t'], d[col]) if t0 <= t <= t1 and isinstance(x, float)]
    return statistics.median(v) if len(v) >= 5 else None


def _lidar_segment(lid, names, pose, a, b, mount_yaw_deg):
    """Wall changes between the still windows around a travel segment, vs ODOM."""
    pre, post = (a - 1.2, a - 0.2), (b + 0.8, b + 1.8)
    out = dict(windows_s=[[_r(pre[0], 2), _r(pre[1], 2)], [_r(post[0], 2), _r(post[1], 2)]])
    for n in names:
        v = {k: (_window_median(lid, f'{n}_{k}', *pre), _window_median(lid, f'{n}_{k}', *post))
             for k in ('d_m', 'normal_deg', 's_min_m', 's_max_m')}
        if v['d_m'][0] is None or v['d_m'][1] is None:
            out[n] = None
            continue
        _, dd = _window(lid, a, b, f'{n}_d_m')
        dd = [x for x in dd if isinstance(x, float)]
        w = dict(d_start_m=_r(v['d_m'][0], 4), delta_d_mm=_r((v['d_m'][1] - v['d_m'][0]) * 1000, 1),
                 dyaw_deg=_r(-(v['normal_deg'][1] - v['normal_deg'][0]), 3),
                 delta_s_min_mm=_r((v['s_min_m'][1] - v['s_min_m'][0]) * 1000, 1) if None not in v['s_min_m'] else None,
                 delta_s_max_mm=_r((v['s_max_m'][1] - v['s_max_m'][0]) * 1000, 1) if None not in v['s_max_m'] else None,
                 d_range_during_mm=_r((max(dd) - min(dd)) * 1000, 1) if dd else None,
                 normal_deg=_r(v['normal_deg'][0], 2))
        if pose and mount_yaw_deg is not None:
            ps = [(_window_median(pose, c, *pre), _window_median(pose, c, *post)) for c in ('x_mm', 'y_mm', 'yaw_deg')]
            if all(x is not None for pair in ps for x in pair):
                # ODOM body displacement in the start body frame -> laser frame -> along the wall normal.
                y0 = math.radians(ps[2][0])
                dx, dy = ps[0][1] - ps[0][0], ps[1][1] - ps[1][0]
                bx, by = math.cos(y0) * dx + math.sin(y0) * dy, -math.sin(y0) * dx + math.cos(y0) * dy
                m = math.radians(mount_yaw_deg)
                lx, ly = math.cos(m) * bx + math.sin(m) * by, -math.sin(m) * bx + math.cos(m) * by
                nr = math.radians(v['normal_deg'][0])
                w['odom_predicted_delta_d_mm'] = _r(-(lx * math.cos(nr) + ly * math.sin(nr)), 1)
                w['odom_predicted_delta_s_mm'] = _r(-(-lx * math.sin(nr) + ly * math.cos(nr)), 1)
                # A side wall measures along its normal. Remove the forward component
                # using ODOM while retaining LiDAR as the lateral measurement.
                body_normal = nr + m
                if abs(math.sin(body_normal)) >= math.cos(math.radians(30)):
                    change_mm = (v['d_m'][1] - v['d_m'][0]) * 1000
                    w['lateral_mm'] = _r((-change_mm - bx * math.cos(body_normal)) / math.sin(body_normal), 1)
                w['odom_dyaw_deg'] = _r((ps[2][1] - ps[2][0] + 180) % 360 - 180, 3)
        out[n] = w
    return out


# ---------------------------------------------------------------- reading

def load(rundir, ch):
    path = Path(rundir) / 'signals' / f'{ch}.csv.gz'
    if not path.exists():
        return None
    with gzip.open(path, 'rt', newline='') as f:
        r = csv.reader(f)
        cols = next(r)
        data = {c: [] for c in cols}
        for line in r:
            for c, x in zip(cols, line):
                if x == '':
                    data[c].append(None)
                else:
                    try:
                        data[c].append(float(x))
                    except ValueError:
                        data[c].append(x)
    return data


def _q(values, p):
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    return v[min(len(v) - 1, max(0, math.ceil(p * len(v)) - 1))]


def _std(values):
    v = [x for x in values if x is not None]
    return statistics.pstdev(v) if len(v) > 1 else None


def dominant_frequency(t, x, f_min=0.25):
    """Peak of a Goertzel scan on a uniformly resampled series -> (Hz, variance share, nyquist) or None."""
    pts = [(a, b) for a, b in zip(t, x) if a is not None and b is not None]
    if len(pts) < 32:
        return None
    ts = [p[0] for p in pts]
    dts = sorted(b - a for a, b in zip(ts, ts[1:]) if b > a)
    if not dts:
        return None
    dt = dts[len(dts) // 2]
    n = int((ts[-1] - ts[0]) / dt)
    if n < 32:
        return None
    n = min(n, 4096)
    dt = (ts[-1] - ts[0]) / n
    u, j = [], 0
    for k in range(n):
        tk = ts[0] + k * dt
        while j + 1 < len(ts) - 1 and ts[j + 1] < tk:
            j += 1
        a, b = pts[j], pts[j + 1]
        u.append(a[1] + (b[1] - a[1]) * (tk - a[0]) / (b[0] - a[0]) if b[0] > a[0] else a[1])
    mean = sum(u) / n
    u = [(v - mean) * (0.5 - 0.5 * math.cos(2 * math.pi * k / (n - 1))) for k, v in enumerate(u)]   # Hann
    var = sum(v * v for v in u)
    if var <= 0:
        return None
    nyq = 0.5 / dt
    best, best_p, f = None, 0.0, f_min
    df = max(0.05, 1.0 / (n * dt))
    while f < nyq:
        w = 2 * math.pi * f * dt
        c = 2 * math.cos(w)
        s1 = s2 = 0.0
        for v in u:
            s1, s2 = v + c * s1 - s2, s1
        p = s1 * s1 + s2 * s2 - c * s1 * s2
        if p > best_p:
            best, best_p = f, p
        f += df
    if best is None:
        return None
    # Share of variance near the peak (+-1 bin); Parseval with Hann: power per bin ~ 2|X|^2/n.
    share = min(1.0, 2.0 * best_p / n / var * 3)
    return round(best, 2), round(share, 2), round(nyq, 2)


def _nearest(ts, t):
    i = bisect.bisect_left(ts, t)
    if i == 0:
        return 0
    if i >= len(ts):
        return len(ts) - 1
    return i if ts[i] - t < t - ts[i - 1] else i - 1


def _segments(cmds, min_rpm=5.0, min_s=0.5):
    """Travel segments: every available unit commanding |wheel| > min_rpm."""
    units = [c for c in cmds.values() if c]
    if not units:
        return []
    base = units[0]
    segs, start = [], None
    for k, t in enumerate(base['t']):
        moving = all(abs(c['wheel_rpm'][_nearest(c['t'], t)] or 0) > min_rpm for c in units)
        if moving and start is None:
            start = t
        elif not moving and start is not None:
            if t - start >= min_s:
                segs.append((start, t))
            start = None
    if start is not None and base['t'][-1] - start >= min_s:
        segs.append((start, base['t'][-1]))
    return segs


def _window(d, t0, t1, *cols):
    idx = [k for k, t in enumerate(d['t']) if t0 <= t <= t1]
    return [[d[c][k] for k in idx] for c in ('t',) + cols]


def _r(x, n=3):
    return None if x is None else round(x, n)


def drive_load(cmd, state, diag, start, end):
    """Pair current commands with nearby same-unit speed and applied trajectory."""
    if not diag or not state['t']:
        return None
    by_seq = dict(zip(cmd['seq'], cmd['wheel_rpm']))
    times, raw = _window(diag, start, end, 'drive_mode_cmd_raw')
    pairs = []
    for t, current in zip(times, raw):
        i = _nearest(state['t'], t)
        rpm = state['wheel_rpm'][i]
        target = by_seq.get(state['applied_seq'][i])
        if (current is None or rpm is None or target is None or abs(target) < 5
                or abs(state['t'][i] - t) > .05 or not start <= state['t'][i] <= end):
            continue
        pairs.append((target, rpm, current))
    if not pairs:
        return None
    rolling = [(abs(current) / abs(rpm)) for _, rpm, current in pairs if abs(rpm) >= 5]
    return dict(samples=len(pairs), rolling_samples=len(rolling),
                target_median_rpm=_r(statistics.median(target for target, _, _ in pairs), 2),
                measured_median_rpm=_r(statistics.median(rpm for _, rpm, _ in pairs), 2),
                tracking_median=_r(statistics.median(rpm / target for target, rpm, _ in pairs)),
                drive_cmd_abs_median_raw=_r(statistics.median(abs(current) for _, _, current in pairs), 1),
                drive_cmd_per_measured_rpm_median_raw=_r(statistics.median(rolling), 2) if rolling else None)


def summarize(rundir):
    rundir = Path(rundir)
    manifest = json.loads((rundir / 'manifest.json').read_text())
    events = [json.loads(l) for l in (rundir / 'events.jsonl').read_text().splitlines() if l.strip()]
    units = sorted({int(ch[1]) for ch in manifest['channels'] if ch[0] == 'u' and ch[1].isdigit()})
    cmds = {u: load(rundir, f'u{u}_cmd') for u in units}
    states = {u: load(rundir, f'u{u}_state') for u in units}
    diags = {u: load(rundir, f'u{u}_diag') for u in units}
    pose = load(rundir, 'odom_pose')
    yawfb = load(rundir, 'yaw_fb')
    inp = load(rundir, 'input')
    lid = load(rundir, 'lidar_walls')
    lidar_meta = manifest.get('lidar') or {}
    warnings = []
    segments = []
    phases = [e for e in events if e.get('event') == 'auto_phase' and e.get('t_rel') is not None]
    phase_times = [e['t_rel'] for e in phases]
    for a, b in _segments(cmds):
        seg = dict(t0=_r(a, 2), t1=_r(b, 2), duration_s=_r(b - a, 2), units={})
        phase_index = bisect.bisect_right(phase_times, a) - 1
        if phase_index >= 0 and phases[phase_index]['phase'] in ('out', 'back'):
            phase = phases[phase_index]
            seg.update(trial=phase['trial'], trial_name=phase.get('trial_name'), leg=phase['phase'])
        if inp:
            modes = [m for t, m in zip(inp['t'], inp['mode']) if a <= t <= b and m]
            seg['mode'] = max(set(modes), key=modes.count) if modes else None
        for u in units:
            c, s, dg = cmds[u], states[u], diags[u]
            if not c or not s:
                continue
            ct, cw, ca, cr = _window(c, a, b, 'wheel_rpm', 'steer_deg', 'steer_rate_dps')
            st, sw, sa, sr, m1, m2 = _window(s, a, b, 'wheel_rpm', 'steer_deg', 'steer_rate_dps', 'm1_rpm', 'm2_rpm')
            werr, aerr = [], []
            for t, w, ang in zip(st, sw, sa):
                k = _nearest(c['t'], t)
                if w is not None:
                    werr.append(w - c['wheel_rpm'][k])
                if ang is not None:
                    aerr.append(ang - c['steer_deg'][k])
            info = dict(
                wheel=dict(cmd_mean_rpm=_r(statistics.mean(cw), 2) if cw else None,
                           error_median_rpm=_r(_q(werr, .5), 2), error_abs_p95_rpm=_r(_q([abs(e) for e in werr], .95), 2),
                           ripple_std_rpm=_r(_std(sw), 2), ripple_peak=dominant_frequency(st, sw)),
                steer=dict(error_abs_p95_deg=_r(_q([abs(e) for e in aerr], .95), 2),
                           rate_std_dps=_r(_std(sr), 2), rate_peak=dominant_frequency(st, sr),
                           cmd_rate_std_dps=_r(_std(cr), 2), cmd_rate_peak=dominant_frequency(ct, cr)))
            if dg:
                load_metrics = drive_load(c, s, dg, a, b)
                if load_metrics is not None:
                    info['drive_load'] = load_metrics
                _, sc, dc, di = _window(dg, a, b, 'steer_mode_cmd_raw', 'drive_mode_cmd_raw', 'drive_integral_raw')
                peaks = [max(abs(x + y), abs(x - y)) for x, y in zip(sc, dc) if x is not None and y is not None]
                info['current'] = dict(cmd_peak_p95_raw=_q(peaks, .95),
                                       limit_fraction=_r(sum(p >= CURRENT_LIMIT_RAW - 2 for p in peaks) / len(peaks), 3) if peaks else None,
                                       drive_integral_abs_p95_raw=_q([abs(x) for x in di if x is not None], .95),
                                       samples=len(peaks))
            for name, part in (('wheel', 'ripple_peak'), ('steer', 'rate_peak')):
                pk = info[name][part]
                if pk and pk[0] > 0.8 * pk[2] and pk[1] >= 0.3:
                    warnings.append(f'u{u} {name} peak {pk[0]}Hz near nyquist {pk[2]}Hz in segment {seg["t0"]}-{seg["t1"]}s: possibly aliased')
            seg['units'][str(u)] = info
        if pose:
            pt, x, y, yaw, yr, val = _window(pose, a, b, 'x_mm', 'y_mm', 'yaw_deg', 'yaw_rate_dps', 'validity')
            good = [(t, xx, yy, aa, rr) for t, xx, yy, aa, rr, vv in zip(pt, x, y, yaw, yr, val) if vv is not None and int(vv) & 7 == 7]
            if len(good) >= 2:
                s0, s1 = good[0], good[-1]
                c0, s0r = math.cos(math.radians(s0[3])), math.sin(math.radians(s0[3]))
                dx, dy = s1[1] - s0[1], s1[2] - s0[2]
                seg['body'] = dict(dx_mm=_r(c0 * dx + s0r * dy, 1), dy_mm=_r(-s0r * dx + c0 * dy, 1),
                                   dyaw_deg=_r((s1[3] - s0[3] + 180) % 360 - 180, 2),
                                   yaw_rate_std_dps=_r(_std([g[4] for g in good]), 3),
                                   yaw_rate_peak=dominant_frequency([g[0] for g in good], [g[4] for g in good]))
                origin = next((e for e in reversed(events) if e.get('event') == 'auto_origin'
                               and e.get('t_rel', math.inf) <= a), None)
                if origin:
                    angle = math.radians(origin['yaw_deg'])
                    cross = [-(g[1] - 1000 * origin['x_m']) * math.sin(angle)
                             + (g[2] - 1000 * origin['y_m']) * math.cos(angle) for g in good]
                    seg['body']['max_abs_cross_track_mm'] = _r(max(map(abs, cross)), 1)
        if yawfb:
            _, act, err, app = _window(yawfb, a, b, 'hold_active', 'hold_error_deg', 'applied_yaw_rpm')
            on = [(e, p) for f, e, p in zip(act, err, app) if f]
            if on:
                amax = max(abs(p or 0) for _, p in on)
                seg['yaw_hold'] = dict(active_fraction=_r(len(on) / len(act), 3),
                                       error_abs_p95_deg=_r(_q([abs(e) for e, _ in on if e is not None], .95), 3),
                                       applied_abs_max_rpm=_r(amax, 3),
                                       at_max_fraction=_r(sum(abs(p or 0) >= .98 * amax for _, p in on) / len(on), 3) if amax > 0 else 0)
        if lid:
            seg['lidar'] = _lidar_segment(lid, lidar_meta.get('walls', []), pose, a, b, lidar_meta.get('mount_yaw_deg'))
        segments.append(seg)
    for ch, info in manifest['channels'].items():
        if info.get('max_gap_s') and info.get('median_interval_s') and info['max_gap_s'] > 10 * info['median_interval_s'] and info['max_gap_s'] > .2:
            warnings.append(f'{ch}: max gap {info["max_gap_s"]}s (median {info["median_interval_s"]:.4f}s)')
    if manifest.get('decode_errors'):
        warnings.append(f'decode errors {manifest["decode_errors"]}')
    duration = max((info.get('rows') and _last_t(rundir, ch) or 0) for ch, info in manifest['channels'].items()) if manifest['channels'] else 0
    summary = dict(
        format=FORMAT, manifest='manifest.json',
        run=dict(duration_s=_r(duration, 2), units=units, notes=manifest.get('notes'),
                 channels={ch: dict(rows=i['rows'], rate_hz=i['rate_hz'], nyquist_hz=i['nyquist_hz'], max_gap_s=i['max_gap_s'])
                           for ch, i in manifest['channels'].items()},
                 events=[dict(t=e.get('t_rel'), event=e.get('event'), **{k: v for k, v in e.items() if k not in ('t', 't_rel', 'event')})
                         for e in events[:50]],
                 unknown_frames=manifest.get('unknown_frames')),
        segments=segments, warnings=warnings,
        how_to_read=dict(
            peak='[Hz, variance share, nyquist Hz]; share<0.3 = no clear oscillation; near nyquist = maybe aliased',
            wire='steer_deg/wheel_rpm are per-unit wire values (unit frame, unit wheel sign); cmd vs state comparable directly',
            drive_load='DIAG drive mode current command in raw units paired with measured wheel speed and applied trajectory. '
                       'The per-rpm median uses samples with at least 5 rpm of measured speed.',
            cmd_rate_vs_rate='oscillation in cmd_rate (host-generated) vs only in rate (unit servo / mechanics)',
            lidar='per wall: still-window medians before/after the segment. delta_d = change of perpendicular '
                  'distance (- = moved toward the wall), dyaw = -change of wall normal (independent of ODOM and mount), '
                  'delta_s_min/max = moves of the two supported wall ends (a real wall end moves by -travel). '
                  'odom_predicted_* need lidar.mount_yaw_deg in the manifest.'),
        how_to_query=[f'python3 tools/linux/runlog.py query {rundir} u1_state --cols t,steer_rate_dps,wheel_rpm --t0 {segments[0]["t0"] if segments else 0} --t1 {(segments[0]["t0"] + 2) if segments else 2} --max-rows 200',
                      f'python3 tools/linux/runlog.py query {rundir} yaw_fb --agg --max-rows 100'])
    (rundir / 'summary.json').write_text(json.dumps(summary, indent=1, ensure_ascii=False) + '\n')
    return summary


def _last_t(rundir, ch):
    d = load(rundir, ch)
    return d['t'][-1] if d and d['t'] else 0


def query(rundir, ch, cols=None, t0=None, t1=None, max_rows=200, agg=False, out=sys.stdout):
    d = load(rundir, ch)
    if d is None:
        raise SystemExit(f'no channel {ch}; available: ' + ', '.join(
            p.name[:-7] for p in sorted((Path(rundir) / 'signals').glob('*.csv.gz'))))
    cols = cols or list(d)
    if 't' not in cols:
        cols = ['t'] + cols
    idx = [k for k, t in enumerate(d['t']) if (t0 is None or t >= t0) and (t1 is None or t <= t1)]
    w = csv.writer(out)
    if not agg:
        step = max(1, math.ceil(len(idx) / max_rows))
        w.writerow(cols + ([f'(every {step}th of {len(idx)})'] if step > 1 else []))
        for k in idx[::step]:
            w.writerow(['' if d[c][k] is None else d[c][k] for c in cols])
        return
    n = max(1, math.ceil(len(idx) / max_rows))
    num = [c for c in cols if c != 't']
    w.writerow(['t0', 't1', 'n'] + [f'{c}_{s}' for c in num for s in ('mean', 'min', 'max')])
    for i in range(0, len(idx), n):
        b = idx[i:i + n]
        row = [d['t'][b[0]], d['t'][b[-1]], len(b)]
        for c in num:
            v = [d[c][k] for k in b if isinstance(d[c][k], float)]
            row += [round(statistics.mean(v), 4), min(v), max(v)] if v else ['', '', '']
        w.writerow(row)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('convert')
    c.add_argument('log')
    c.add_argument('--out', required=True)
    c.add_argument('--alignment')
    c.add_argument('--note', action='append')
    c.add_argument('--lidar', help='lidar_wall_capture.py JSONL recorded during the run')
    c.add_argument('--lidar-mount-yaw-deg', type=float, help='laser x axis relative to body +X (CCW); enables ODOM comparison')
    s = sub.add_parser('summary')
    s.add_argument('rundir')
    q = sub.add_parser('query')
    q.add_argument('rundir')
    q.add_argument('channel')
    q.add_argument('--cols')
    q.add_argument('--t0', type=float)
    q.add_argument('--t1', type=float)
    q.add_argument('--max-rows', type=int, default=200)
    q.add_argument('--agg', action='store_true')
    a = p.parse_args(argv)
    if a.cmd == 'convert':
        out = convert(a.log, a.out, a.alignment, a.note, a.lidar, a.lidar_mount_yaw_deg)
        summary = json.loads((out / 'summary.json').read_text())
        print(f'{out}: {len(summary["segments"])} segments, {len(summary["warnings"])} warnings, '
              f'summary {(out / "summary.json").stat().st_size} B, raw {(out / "raw.jsonl.gz").stat().st_size} B')
    elif a.cmd == 'summary':
        summarize(a.rundir)
        print((Path(a.rundir) / 'summary.json').read_text())
    else:
        query(a.rundir, a.channel, a.cols.split(',') if a.cols else None, a.t0, a.t1, a.max_rows, a.agg)
    return 0


if __name__ == '__main__':
    sys.exit(main())
