#!/usr/bin/env python3
"""Compare the two straight-course fusion modes on a saved raw runner log."""
import argparse
from bisect import bisect_right
import json
import math
from pathlib import Path

from auto_straight import GuardStop, Limits, WallCourse, validate_wall_profile
from odom_feedback import STALE_S, XY_VALID, pose_from_record
from trajectory_evaluate import jsonl, number, phases, stats


def read_run(path):
    events, poses, guards = [], [], []
    for row in jsonl(path):
        tick = number(row.get('t'))
        if 'event' in row and tick is not None:
            events.append(row)
        if 'lidar_guard' in row and tick is not None:
            guards.append((tick, row['lidar_guard']))
        record = row.get('odom_rec')
        if record and record.get('id') == '0x304':
            stamp = number(record.get('received_monotonic_s'))
            if stamp is not None:
                pose = pose_from_record(record, stamp)
                if pose is not None:
                    poses.append((stamp, pose))
    return (sorted(events, key=lambda e: e['t']), sorted(poses, key=lambda p: p[0]),
            sorted(guards, key=lambda g: g[0]))


def replay(path):
    events, poses, guards = read_run(path)
    plans = [e for e in events if e['event'] == 'auto_plan']
    origins = [e for e in events if e['event'] == 'auto_course_origin']
    trials, _ = phases(events)
    end = next((e for e in reversed(events) if e['event'] == 'straight_end'), None)
    if len(plans) != 1 or len(origins) != 1 or not trials or not guards or not poses or end is None:
        raise ValueError('expected one completed recording with a course plan, origin, F405 and runner LiDAR logs')
    entries = plans[0]['plan']['trials']
    first = entries[0]
    profile, normals = first.get('right_wall_profile_m'), first.get('right_wall_normal_profile_deg')
    longest = max(t['leg_m'] for t in entries)
    validate_wall_profile(profile, longest)
    validate_wall_profile(normals, longest, key='right_wall_normal_profile_deg', bounds=(-105.0, -75.0))
    if any(t.get('right_wall_profile_m') != profile or t.get('right_wall_normal_profile_deg') != normals
           for t in entries):
        raise ValueError('expected one right-wall profile pair for the whole recording')
    origin_at = origins[0]['t']
    origin = next((t['origin'][1] for t in trials if t['origin']), None)
    if origin is None:
        raise ValueError('missing course frame')
    # The saved origin and initial LiDAR offset are the exact values used by the runner.
    origin_scan = next((guard['t'] for tick, guard in reversed(guards) if tick <= origin_at), None)
    if origin_scan is None:
        raise ValueError('missing runner LiDAR observation at course origin')
    limits = Limits(plans[0]['front_stop_m'], plans[0]['wheel_cap_rpm'])
    courses = {name: WallCourse(profile, normals, align_observation_time=aligned)
               for name, aligned in [('baseline', False), ('time_aligned', True)]}
    for course in courses.values():
        course.origin = origin
        course.scan_at = origin_scan
        course.lateral_bias_m = origins[0]['lateral_m']
    times = [t for t, _ in poses]
    origin_index = bisect_right(times, origin_at) - 1
    if origin_index < 0 or origin_at - poses[origin_index][0] > STALE_S:
        raise ValueError('missing valid F405 generation at course origin')
    generation = poses[origin_index][1].generation
    stopped, rows = {}, []
    held_wall_scans = []
    for tick, guard in guards:
        if tick > end['t']:
            break
        index = bisect_right(times, tick) - 1
        received, pose = poses[index] if index >= 0 else (None, None)
        pose_ok = (pose is not None and tick - received <= STALE_S and pose.generation == generation
                   and pose.validity & XY_VALID == XY_VALID)
        if tick <= origin_at:
            if pose_ok:
                courses['time_aligned'].remember(pose)
            continue
        row = {'host_s': tick}
        for name, course in courses.items():
            if name in stopped:
                continue
            try:
                if not pose_ok:
                    raise GuardStop('F405 unavailable, stale, invalid or changed generation')
                if tick - guard['t'] > limits.lidar_stale_s:
                    raise GuardStop('LiDAR guard data stale')
                course.remember(pose)
                previous_missing = course.missing_scan_at
                innovation = course.update(pose, guard, limits, tick=tick)
                if previous_missing is None and course.missing_scan_at is not None:
                    held_wall_scans.append(dict(mode=name, missing_host_s=course.missing_scan_at, recovered_host_s=None))
                elif previous_missing is not None and course.missing_scan_at is None:
                    held_wall_scans[-1]['recovered_host_s'] = course.scan_at
            except GuardStop as error:
                stopped[name] = dict(host_s=tick, reason=str(error))
                continue
            row[name] = (course.offset(pose), innovation)
        rows.append(row)
        if len(stopped) == len(courses):
            break

    legs = []
    for trial in trials:
        for leg in trial['legs'].values():
            if leg['end_host_s'] is None:
                continue
            samples = [r for r in rows if leg['start_host_s'] <= r['host_s'] <= leg['end_host_s']]
            result = {'trial': trial['name'], **leg}
            for name in courses:
                states = [r[name] for r in samples if name in r]
                scans = [innovation for _, innovation in states if innovation is not None]
                result[name] = dict(
                    ticks=len(states), wall_updates=len(scans),
                    lateral_innovation_mm=stats([1000 * lateral for lateral, _, _ in scans]),
                    yaw_innovation_deg=stats([yaw for _, yaw, _ in scans]),
                    odom_wall_receive_skew_ms=stats([1000 * skew for _, _, skew in scans]),
                )
            shared = [(r['baseline'][0], r['time_aligned'][0]) for r in samples
                      if all(name in r for name in courses)]
            result['estimate_difference'] = dict(
                paired_ticks=len(shared),
                along_mm=stats([1000 * (b[0] - a[0]) for a, b in shared]),
                lateral_mm=stats([1000 * (b[1] - a[1]) for a, b in shared]),
                yaw_deg=stats([math.remainder(b[2] - a[2], 360.0) for a, b in shared]),
            )
            legs.append(result)
    return dict(recorded_stop_reason=end.get('reason'), fusion_replay_stops=stopped,
                held_wall_scans=held_wall_scans, legs=legs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('drive_log', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    try:
        report = json.dumps(replay(args.drive_log), indent=2, ensure_ascii=False, allow_nan=False)
        if args.output:
            with args.output.open('x') as stream:
                stream.write(report + '\n')
        else:
            print(report)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == '__main__':
    main()
