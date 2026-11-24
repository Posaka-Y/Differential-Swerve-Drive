"""Offline F405/course rotation and spatially matched right-wall comparison."""
import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

from lidar_wall_capture import decode_ranges
from trajectory_evaluate import Series, amcl_data, jsonl, wrap_deg


def robust(values, floor):
    values = np.asarray(values)
    mid = np.median(values)
    keep = np.abs(values-mid) <= max(floor, 3*1.4826*np.median(np.abs(values-mid)))
    return np.median(values[keep])


def rotation(deg):
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    return np.array([[c, -s], [s, c]])


def read_leg(directory):
    events, poses, generations = [], [], set()
    for row in jsonl(directory/'drive.jsonl'):
        if row.get('event') == 'straight_leg_input':
            events.append((row['t'], row['direction']))
        rec = row.get('odom_rec', {})
        if rec.get('id') == '0x304':
            v = rec['value']
            pose = None
            if v['validity'] & 63 == 63:
                generations.add(tuple(rec[k] for k in ('boot', 'frame_epoch', 'config_revision')))
                pose = (v['x_mm']/1000, v['y_mm']/1000, v['yaw_deg'], v['vx_mps'])
            poses.append((rec['received_monotonic_s'], pose))
    if len(generations) != 1:
        raise ValueError('need one valid odometry generation')
    return events, Series(poses, .10), generations.pop()


def bins(scan, beams, xy, yaw, mount):
    fit = scan['walls'].get('wall0')
    if not fit:
        return {}
    normal = rotation(fit['normal_deg'])[:, 0]
    ranges = decode_ranges(scan['ranges_mm'])
    valid = np.isfinite(ranges) & (ranges > .02) & (ranges <= 8)
    points = beams[valid] * ranges[valid, None]
    points = points[np.abs(points @ normal-fit['d_m']) < .08]
    course = (points+mount) @ rotation(yaw).T + xy
    # Each physical strip contributes equally despite varying angular sampling.
    groups = {}
    for x, y in course:
        groups.setdefault(math.floor(x/.10), []).append(y)
    return {i: np.median(v) for i, v in groups.items() if len(v) >= 2}


def scans(directory, a, b):
    for scan in jsonl(directory/'lidar.jsonl'):
        if scan.get('event') == 'lidar_start':
            if scan.get('mount_yaw_deg') != 0:
                raise ValueError('expected zero mounting yaw')
            angles = scan['angle_min'] + np.arange(scan['n_ranges'])*scan['angle_increment']
            beams = np.column_stack((np.cos(angles), np.sin(angles)))
        elif a <= scan['t'] <= b and 'walls' in scan:
            yield scan, beams


def analyze(out, back, mount):
    events, odom, gen = read_leg(out)
    if not events or events[0][1] != 1:
        raise ValueError('expected a recorded outbound leg')
    start = events[0][0]
    start_poses = [p for _, p in odom.between(start-1.2, start-.25) if p]
    if len(start_poses) < 10 or max(abs(p[3]) for p in start_poses) > .005:
        raise ValueError('invalid static origin')
    origin = np.median(start_poses, axis=0)
    static = list(scans(out, start-1.2, start-.25))
    normals = [s['walls']['wall0']['normal_deg'] for s, _ in static if s['walls'].get('wall0')]
    if len(normals) < 10:
        raise ValueError('insufficient static wall observations')
    theta = -90-robust(normals, .03)
    course_rotation = rotation(theta-origin[2])
    def center_gap(fit):
        return fit['d_m'] + np.dot(mount, rotation(fit['normal_deg'])[:, 0])

    origin_gap = robust([center_gap(s['walls']['wall0']) for s,_ in static
                         if s['walls'].get('wall0')], .002)
    template = {}
    for scan, beams in static:
        for i, y in bins(scan, beams, np.zeros(2), theta, mount).items():
            template.setdefault(i, []).append(y)
    template = {i: robust(v, .003) for i, v in template.items() if len(v) >= len(static)/2}
    amcl = out/'amcl-monitored.jsonl'
    amcl_yaws = [v[2] for t, v in amcl_data(amcl if amcl.is_file() else None) if t is not None and start-1.2 <= t <= start-.25 and v]
    summary = dict(theta_wall_deg=theta, odom_yaw_deg=origin[2], wall_scans=len(normals),
                   amcl_map_deg=robust(amcl_yaws, .03) if amcl_yaws else None)
    local_map = {i: y for i, y in template.items() if abs((i+.5)*.10) <= .85}
    last_key_x = 0.
    rows = []
    records = [(out, events, odom)]
    if back:
        rev_events, rev_odom, rev_gen = read_leg(back)
        if rev_gen != gen:
            raise ValueError('saved-origin generation mismatch')
        records.append((back, rev_events, rev_odom))
    for directory, inputs, poses in records:
        for (t0, direction), (t1, neutral) in zip(inputs, inputs[1:]):
            if direction == 0 or neutral != 0:
                continue
            # Classify from measured speed relative to that leg's median cruise.
            speeds = [abs(p[3]) for _, p in poses.between(t0,t1) if p]
            cruise = np.median(speeds)
            # Find the first/last sustained cruise-speed windows (0.3 s).
            running = [(t, abs(p[3])) for t, p in poses.between(t0, t1) if p]
            times, speed = np.array(running).T
            centers = np.arange(t0+.15, t1-.15, .1)
            fast = [t for t in centers if np.median(speed[(times>=t-.15)&(times<=t+.15)]) >= .85*cruise]
            if not fast:
                raise ValueError('no sustained cruise window')
            for scan, beams in scans(directory,t0-1.2,t1+1.05):
                t = scan['t']
                pose = poses.at(t)
                if pose is None:
                    continue
                xy = course_rotation @ (np.array(pose[:2])-origin[:2])
                yaw = wrap_deg(pose[2]-origin[2])
                patch = bins(scan, beams, xy, theta+yaw, mount)
                # Near-body common strips reduce leverage of heading uncertainty.
                diffs = [template[i]-v for i,v in patch.items()
                         if i in template and abs((i+.5)*.10-xy[0]) <= .85]
                common = [template[i]-y for i,y in patch.items() if i in template]
                fit = scan['walls'].get('wall0')
                gap_mm = 1000*(center_gap(fit)-origin_gap) if fit else None
                nearby = {i:v for i,v in patch.items() if abs((i+.5)*.10-xy[0]) <= .85}
                shared = [local_map[i]-y for i,y in nearby.items() if i in local_map]
                chained = np.median(shared) if len(shared) >= 4 else None
                if (direction > 0 and chained is not None and xy[0]-last_key_x >= .35):
                    for i, y in nearby.items():
                        local_map.setdefault(i, y+chained)
                    last_key_x = xy[0]
                phase = ('pre' if t<t0 else 'settle' if t>=t1 else 'accel' if t<fast[0] else 'decel' if t>fast[-1] else 'cruise')
                rows.append(dict(leg='out' if direction>0 else 'back', t_s=t-t0,
                                 phase=phase, x_m=xy[0], pred_mm=1000*xy[1], yaw_deg=yaw,
                                 amcl_pred_mm=(1000*(rotation(summary['amcl_map_deg']-theta)@xy)[1]
                                               if amcl_yaws else None),
                                 gap_mm=gap_mm, common_count=len(common),
                                 common_mm=1000*np.median(common) if len(common)>=4 else None,
                                 common_mad_mm=(1000*np.median(np.abs(common-np.median(common)))
                                                if len(common)>=4 else None),
                                 chain_mm=1000*chained if chained is not None else None,
                                 matched_bins=len(diffs), residual_mm=1000*np.median(diffs)
                                 if len(diffs)>=4 else None))
    return summary, rows


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('out', type=Path)
    p.add_argument('--back', type=Path)
    p.add_argument('--mount-xy', nargs=2, required=True, type=float)
    p.add_argument('--csv', type=Path, required=True)
    a = p.parse_args()
    summary, rows = analyze(a.out, a.back, np.array(a.mount_xy))
    with a.csv.open('x') as stream:
        writer = csv.DictWriter(stream, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(summary))
