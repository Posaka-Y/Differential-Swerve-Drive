#!/usr/bin/env python3
"""Compare stationary LiDAR headings on fixed side-wall intervals."""
import argparse
import json
import math
from pathlib import Path

import numpy as np

from lidar_wall_capture import decode_ranges
from lidar_walls import fit_line, points


def rotation(rad):
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, -s], [s, c]])


def wrap(deg):
    return (deg + 180) % 360 - 180


def independent_headings(reference):
    """Return measured headings and conservative reading bounds in degrees."""
    stops = reference['stops']
    if 'start' not in stops or not set(stops) <= {'start', 'turn', 'finish'}:
        raise ValueError('reference requires start and recognized stop names')
    if len(stops) < 2:
        raise ValueError('reference requires a second measured stop')

    result = {}
    if 'separation_mm' in reference:
        span = reference['separation_mm']
        error = reference['reading_error_mm']
        if not (math.isfinite(span) and math.isfinite(error) and 0 < 2 * error < span):
            raise ValueError('front/rear spacing must exceed the positive reading-error bound')
        for name, reading in stops.items():
            delta = reading['front_mm'] - reading['rear_mm']
            if not math.isfinite(delta) or abs(delta) + 2 * error >= span:
                raise ValueError(f'{name}: offsets inconsistent with body point spacing')
            lo, center, hi = (math.degrees(math.asin(d / span))
                              for d in (delta - 2 * error, delta, delta + 2 * error))
            result[name] = (center, max(center - lo, hi - center))
    else:
        error = reference['angular_error_deg']
        if not math.isfinite(error) or not 0 < error < 90:
            raise ValueError('expected a positive angular reading-error bound')
        for name, reading in stops.items():
            angle = reading['yaw_deg']
            if not math.isfinite(angle):
                raise ValueError(f'{name}: nonfinite gauge reading')
            result[name] = (wrap(angle), error)
    return result


def compare_reference(report, reference):
    headings = independent_headings(reference)
    start, start_bound = headings['start']
    truth = {name: dict(yaw_delta_deg=wrap(yaw - start), reading_bound_deg=bound + start_bound)
             for name, (yaw, bound) in headings.items() if name != 'start'}
    for patch in report['patches']:
        if not patch['complete']:
            continue
        for name, observed in truth.items():
            if name not in patch['windows']:
                raise ValueError(f'{name}: no corresponding stop in the drive log')
            row = patch['windows'][name]
            for sensor in ('lidar', 'balanced_lidar', 'odom'):
                if f'{sensor}_yaw_delta_deg' not in row:
                    continue
                error = wrap(row[f'{sensor}_yaw_delta_deg'] - observed['yaw_delta_deg'])
                row[f'{sensor}_minus_reference_deg'] = error
    report['independent_reference'] = truth
    return report


def patch_points(laser_points, start_pose, pose, mount, normal, distance, lo, hi, band):
    """Select in the fixed start-laser frame, and return points in the raw laser frame."""
    sx, sy, syaw = start_pose
    x, y, yaw = pose
    mount_xy = np.asarray(mount[:2])
    start_r = rotation(syaw)
    base_delta = np.array([x - sx, y - sy])
    laser_delta = base_delta + (rotation(yaw) - start_r) @ mount_xy
    world_to_start_laser = rotation(-syaw - mount[2])
    anchored = laser_points @ rotation(yaw - syaw).T + world_to_start_laser @ laser_delta
    tangent = np.array([-normal[1], normal[0]])
    along = anchored @ tangent
    use = (along >= lo) & (along < hi) & (np.abs(anchored @ normal - distance) <= band)
    return laser_points[use], along[use]


def fit_balanced(points_in_patch, bin_ids):
    """Give each occupied spatial bin one representative in the line fit."""
    representatives = np.array([np.median(points_in_patch[bin_ids == index], axis=0)
                                for index in np.unique(bin_ids)])
    return fit_line(representatives)


def windows(drive):
    events = {}
    poses = []
    generations = set()
    completion = None
    for line in drive.open():
        row = json.loads(line)
        phase = None
        if row.get('event') == 'auto_origin':
            phase = 'start'
        elif row.get('phase') == 'back':
            phase = 'turn'
        elif row.get('event') == 'auto_done':
            phase = 'finish'
        elif row.get('event') == 'straight_end':
            completion = row.get('reason')
        if phase is not None:
            if phase in events:
                raise ValueError('split the log into single round trips')
            events[phase] = row['t']
        r = row.get('odom_rec', {})
        v = r.get('value', {})
        if r.get('id') == '0x304' and v['validity'] & 0x3f == 0x3f:
            poses.append((r['received_monotonic_s'], v))
            generations.add(tuple(r[k] for k in ('boot', 'frame_epoch', 'config_revision')))
    if completion == 'automatic outbound completed' and set(events) == {'start', 'finish'}:
        events['turn'] = events.pop('finish')
    elif completion != 'automatic plan completed' or set(events) != {'start', 'turn', 'finish'}:
        raise ValueError('need a completed outbound run or single round trip')
    if len(generations) != 1:
        raise ValueError('need a single ODOM generation')
    result = {}
    for name, t in events.items():
        data = [v for stamp, v in poses if t - 1.3 <= stamp <= t - .2]
        if (len(data) < 20 or any(math.hypot(v['vx_mps'], v['vy_mps']) > .005
                                  or abs(v['yaw_degps']) > 1 for v in data)):
            raise ValueError(f'{name}: expected at least 20 stationary ODOM samples')
        xyz = np.asarray([[v['x_mm'] / 1000, v['y_mm'] / 1000, math.radians(v['yaw_deg'])] for v in data])
        if not np.isfinite(xyz).all():
            raise ValueError(f'{name}: nonfinite ODOM pose')
        xyz[:, 2] = np.unwrap(xyz[:, 2])
        xyz = np.median(xyz, axis=0)
        result[name] = (t - 1.3, t - .2, xyz)
    return result


def load_scans(path, still):
    grouped = {name: [] for name in still}
    with path.open() as stream:
        metadata = json.loads(next(stream))
        if metadata.get('clock') != 'viewer receipt monotonic':
            raise ValueError('expected the shared LiDAR host receipt clock')
        for line in stream:
            scan = json.loads(line)
            for name, (a, b, _) in still.items():
                if a <= scan['t'] <= b:
                    raw, _ = points(metadata['angle_min'], metadata['angle_increment'],
                                    decode_ranges(scan['ranges_mm']), max_range=12)
                    grouped[name].append(raw)
    return grouped


def analyze(drive, lidar, mount, wall_normal, distance, patches):
    still = windows(drive)
    scan_groups = load_scans(lidar, still)
    start = still['start'][2]
    n = np.array([math.cos(math.radians(wall_normal)), math.sin(math.radians(wall_normal))])
    output = []
    for lo, hi in patches:
        if hi - lo < .4:
            raise ValueError('each wall patch must span at least 0.4 m')
        fits = {}
        for name, scans in scan_groups.items():
            current = still[name][2]
            good = []
            for raw in scans:
                q, along = patch_points(raw, start, current, mount, n, distance, lo, hi, .08)
                if len(q) < 18 or np.ptp(along) < .75 * (hi - lo):
                    continue
                bins = np.floor(8 * (along - lo) / (hi - lo))
                if len(np.unique(bins)) < 6:
                    continue
                angle, _, rms = fit_line(q)
                if rms <= .015:
                    balanced_angle, _, balanced_rms = fit_balanced(q, bins)
                    good.append((math.degrees(angle), rms * 1000,
                                 math.degrees(balanced_angle), balanced_rms * 1000))
            row = dict(matched=len(good), total=len(scans))
            if good:
                angles, rmss, balanced_angles, balanced_rmss = np.asarray(good).T
                ref = angles[0]
                balanced_ref = balanced_angles[0]
                relative = np.asarray([wrap(a - ref) for a in angles])
                row.update(normal_deg=wrap(ref + float(np.median(relative))),
                           yaw_scatter_deg=float(np.std(relative)),
                           fit_rms_mm=float(np.median(rmss)),
                           balanced_normal_deg=wrap(balanced_ref + float(np.median(
                               [wrap(a - balanced_ref) for a in balanced_angles]))),
                           balanced_fit_rms_mm=float(np.median(balanced_rmss)))
            fits[name] = row
        item = dict(span_m=[lo, hi], windows=fits)
        if all(r['matched'] >= 10 and r['matched'] >= .8 * r['total'] for r in fits.values()):
            initial = fits['start']['normal_deg']
            for name in fits.keys() - {'start'}:
                lidar_yaw = wrap(initial - fits[name]['normal_deg'])
                odom_yaw = wrap(math.degrees(still[name][2][2] - start[2]))
                balanced_yaw = wrap(fits['start']['balanced_normal_deg'] - fits[name]['balanced_normal_deg'])
                fits[name].update(lidar_yaw_delta_deg=lidar_yaw, odom_yaw_delta_deg=odom_yaw,
                                  lidar_minus_odom_deg=wrap(lidar_yaw - odom_yaw),
                                  balanced_lidar_yaw_delta_deg=balanced_yaw,
                                  balanced_lidar_minus_odom_deg=wrap(balanced_yaw - odom_yaw))
            item['complete'] = True
        else:
            item['complete'] = False
        output.append(item)
    return dict(mount_xy_yaw_rad=mount, wall_normal_deg=wall_normal, wall_distance_m=distance, patches=output)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('drive', type=Path)
    p.add_argument('lidar', type=Path)
    p.add_argument('--normal-deg', required=True, type=float)
    p.add_argument('--distance-m', required=True, type=float)
    p.add_argument('--mount', required=True, nargs=3, type=float, metavar=('X_M', 'Y_M', 'YAW_RAD'))
    p.add_argument('--patch', action='append', nargs=2, type=float, required=True, metavar=('START_M', 'END_M'))
    p.add_argument('--reference', type=Path, help='Independent front/rear measurements or gauge readings (JSON)')
    args = p.parse_args()
    if (not all(map(math.isfinite, (*args.mount, args.normal_deg, args.distance_m,
                                  *(x for span in args.patch for x in span)))) or args.distance_m <= 0):
        p.error('expected finite geometry and a positive wall distance')
    report = analyze(args.drive, args.lidar, args.mount, args.normal_deg, args.distance_m, args.patch)
    if args.reference is not None:
        compare_reference(report, json.loads(args.reference.read_text()))
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
