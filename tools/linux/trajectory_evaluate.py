#!/usr/bin/env python3
"""Evaluate logged straight trials against the commanded line on the host monotonic clock."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
import csv
from dataclasses import asdict, dataclass
import gzip
from itertools import combinations
import json
import math
from pathlib import Path
from statistics import median

from lidar_front_profile import FrontProfile, FrontScanGeometry
from local_pose import load_reference, wrap_deg


@dataclass(frozen=True)
class StraightReference:
    x_m: float
    y_m: float
    yaw_deg: float

    def project(self, pose):
        x, y, yaw = pose
        c, s = math.cos(math.radians(self.yaw_deg)), math.sin(math.radians(self.yaw_deg))
        dx, dy = x - self.x_m, y - self.y_m
        return (1000 * (c * dx + s * dy), 1000 * (-s * dx + c * dy), wrap_deg(yaw - self.yaw_deg))

    @staticmethod
    def endpoint(leg, leg_m):
        return 1000 * leg_m if leg == 'out' else 0.0


def number(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def vector(*values):
    values = tuple(map(number, values))
    return values if all(v is not None for v in values) else None


def jsonl(path):
    opener = gzip.open if Path(path).suffix == '.gz' else open
    with opener(path, 'rt') as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def csv_gz(path):
    if path.is_file():
        with gzip.open(path, 'rt', newline='') as stream:
            yield from csv.DictReader(stream)


def pose_values(row):
    values = vector(row.get('x_mm'), row.get('y_mm'), row.get('yaw_deg'))
    validity = number(row.get('validity'))
    if values and validity is not None and int(validity) & 7 == 7:
        return (values[0] / 1000, values[1] / 1000, values[2])
    return None


def motion_values(row, yaw_rate_key):
    validity = number(row.get('validity'))
    if validity is None or int(validity) & 0x38 != 0x38:
        return None
    return vector(row.get('vx_mps'), row.get('vy_mps'), row.get(yaw_rate_key))


def drive_data(path, *, motion_samples=None):
    events, poses = [], []
    if path.is_dir():
        events = list(jsonl(path / 'events.jsonl'))
        for row in csv_gz(path / 'signals' / 'odom_pose.csv.gz'):
            stamp = number(row.get('t_host'))
            generation = (row['boot'], row['epoch'], row['config'])
            poses.append((stamp, pose_values(row), generation))
            if motion_samples is not None:
                motion_samples.append((stamp, motion_values(row, 'yaw_rate_dps'), generation))
    else:
        for row in jsonl(path):
            if 'event' in row:
                events.append(row)
            rec = row.get('odom_rec', {})
            if rec.get('id') == '0x304':
                stamp = number(rec.get('received_monotonic_s', row.get('t')))
                generation = tuple(rec.get(k) for k in ('boot', 'frame_epoch', 'config_revision'))
                values = rec.get('value', {})
                poses.append((stamp, pose_values(values), generation))
                if motion_samples is not None:
                    motion_samples.append((stamp, motion_values(values, 'yaw_degps'), generation))
        if poses and not any(t is not None for t, _, _ in poses):
            raise ValueError('F405 records lack host timestamps; use a converted runlog directory')
    return sorted((e for e in events if number(e.get('t')) is not None), key=lambda e: e['t']), poses


def amcl_data(path):
    if path is None:
        return []
    samples = []
    for row in jsonl(path):
        if row.get('kind') == 'amcl':
            pose = row.get('pose')
        elif 'amcl' in row:
            pose = row['amcl']
        else:
            continue
        stamp = number(row.get('host_s'))
        age = number(row.get('age_s'))
        if row.get('kind') == 'amcl' and stamp is not None and age is not None:
            stamp -= age
        pose = vector(*pose) if isinstance(pose, list) and len(pose) == 3 else None
        samples.append((stamp, (pose[0], pose[1], math.degrees(pose[2])) if pose else None))
    return samples


def lidar_path(drive, path):
    if path is None and drive.is_dir():
        candidate = drive / 'lidar_raw.jsonl.gz'
        if candidate.is_file():
            path = candidate
    return path


def lidar_data(path, wall, mount, mount_yaw_override):
    if path is None:
        return []
    mount_yaw = 0.0
    samples = []
    for row in jsonl(path):
        if row.get('event') == 'lidar_start':
            mount_yaw = number(row.get('mount_yaw_deg', 0))
        if 'walls' not in row and 'ranges_mm' not in row:
            continue
        fit = (row.get('walls') or {}).get(wall) or {}
        values = vector(fit.get('d_m'), fit.get('normal_deg'))
        yaw = mount_yaw if mount_yaw_override is None else mount_yaw_override
        reading = None
        if values and values[0] > 0 and yaw is not None:
            d, normal = values
            normal = wrap_deg(normal + yaw)
            if -135 <= normal <= -45:
                angle = math.radians(normal)
                d += mount[0] * math.cos(angle) + mount[1] * math.sin(angle)
                reading = (d, normal) if d > 0 else None
        samples.append((number(row.get('t')), reading))
    return samples


def front_scans(path, profile, mount_yaw, rx_delay):
    geometry = None
    if path is None:
        return
    for row in jsonl(path):
        if row.get('event') == 'lidar_start':
            geometry = FrontScanGeometry(row, mount_yaw, profile)
            continue
        if 'ranges_mm' not in row and 'walls' not in row:
            continue
        stamp = number(row.get('t'))
        if stamp is not None:
            stamp -= rx_delay
        yield stamp, geometry, row.get('ranges_mm')


def front_projected(scans, profile, f405, mount, gap, start, end):
    rows = []
    for stamp, geometry, encoded in scans:
        if stamp is None:
            rows.append((None, None))
        elif start <= stamp <= end:
            correction = f405.at(stamp)
            ranges = geometry.decode(encoded) if geometry and correction is not None else None
            match = (profile.match(ranges, geometry.bearings, correction, mount, geometry.range)
                     if ranges is not None else None)
            rows.append((stamp, match))
    return Series(rows, gap)


class Series:
    def __init__(self, samples, gap, unavailable_reason=None):
        # Invalid observations are retained so interpolation cannot bridge them.
        self.samples = sorted(((t, v) for t, v in samples if t is not None), key=lambda s: s[0])
        self.times = [t for t, _ in self.samples]
        self.gap = gap
        self.untimed = len(samples) - len(self.samples)
        self.unavailable_reason = unavailable_reason
        self.exclusions = {}

    def between(self, a, b):
        return self.samples[bisect_left(self.times, a):bisect_right(self.times, b)]

    def before(self, t):
        index = bisect_right(self.times, t) - 1
        if index >= 0:
            return self.samples[index]
        return (None, None)

    def at(self, t):
        index = bisect_right(self.times, t)
        if not index:
            return None
        ta, a = self.samples[index - 1]
        if t == ta:
            return a
        if index == len(self.samples):
            return None
        tb, b = self.samples[index]
        if a is None or b is None or tb - ta > self.gap:
            return None
        fraction = (t - ta) / (tb - ta)
        return tuple(
            None if x is None or y is None else
            wrap_deg(x + fraction * wrap_deg(y - x)) if i == 2 else x + fraction * (y - x)
            for i, (x, y) in enumerate(zip(a, b))
        )

    def coverage(self, a, b):
        rows = self.between(a, b)
        issues = []
        start = max(0, bisect_right(self.times, a) - 1)
        stop = bisect_right(self.times, b)
        nearby = self.samples[start:stop + 1]
        if not nearby:
            issues.append((a, b, 'missing'))
        else:
            if nearby[0][0] > a:
                issues.append((a, min(b, nearby[0][0]), 'missing'))
            for (ta, av), (tb, bv) in zip(nearby, nearby[1:]):
                left, right = max(ta, a), min(tb, b)
                if left >= right:
                    continue
                reason = (self.exclusions.get(tb) or self.exclusions.get(ta) or 'invalid'
                          if av is None or bv is None else 'missing' if tb - ta > self.gap else None)
                if reason:
                    if issues and issues[-1][2] == reason and issues[-1][1] == left:
                        issues[-1] = (issues[-1][0], right, reason)
                    else:
                        issues.append((left, right, reason))
            if nearby[-1][0] < b:
                issues.append((max(a, nearby[-1][0]), b, 'missing'))
        unavailable = sum(end - start for start, end, _ in issues)
        return {
            'sample_count': len(rows),
            'invalid_sample_count': sum(v is None for _, v in rows),
            'untimed_sample_count': self.untimed,
            'excluded_samples_by_reason': dict(Counter(self.exclusions[t] for t, v in rows
                                                       if v is None and t in self.exclusions)),
            'coverage_fraction': max(0.0, 1.0 - unavailable / (b - a)) if b > a else None,
            'intervals': [dict(start_host_s=s, end_host_s=e, reason=self.unavailable_reason or r)
                          for s, e, r in issues],
        }


def phases(events, saved_origin=None):
    """Use phase boundaries and retain guard-aborted legs with their actual stop time."""
    origin, trial, active, outbound_only, power_at = None, None, None, False, None
    trials = []
    for e in events:
        kind, t = e.get('event'), e['t']
        if kind == 'auto_plan':
            outbound_only = bool(e.get('outbound_only'))
        elif kind == 'straight_power_requested' and power_at is None:
            power_at = t
        elif kind == 'auto_origin':
            origin = (t, vector(e.get('x_m'), e.get('y_m'), e.get('yaw_deg')))
        elif kind == 'auto_trial_start':
            if active:
                if active['end_host_s'] is None:
                    active['end_host_s'] = t
                if active['stopped_through_host_s'] is None:
                    active['stopped_through_host_s'] = t
            trial = dict(trial=e.get('trial'), name=e.get('trial_name'), wheel_rpm=e.get('wheel_rpm'),
                         leg_m=number(e.get('leg_m')), planned_leg_m=number(e.get('planned_leg_m')),
                         origin=origin, outbound_only=outbound_only, legs={})
            if origin is None or origin[1] is None or trial['leg_m'] is None or trial['leg_m'] <= 0:
                raise ValueError('trial lacks a valid auto_origin or leg_m')
            trials.append(trial)
            active = None
        elif kind == 'auto_phase' and (trial is not None or saved_origin is not None):
            phase = e.get('phase')
            if phase == 'back' and trial is None:
                trial = dict(trial=e.get('trial'), name=e.get('trial_name'), wheel_rpm=e.get('wheel_rpm'),
                             leg_m=number(e.get('leg_m')), planned_leg_m=None, origin=saved_origin,
                             outbound_only=False, return_only=True, legs={})
                trials.append(trial)
            if active and active.get('end_host_s') is None:
                active['end_host_s'] = t
            if (active and active.get('stopped_through_host_s') is None and
                    phase not in ('dwell_' + active['leg'], 'return_dwell')):
                active['stopped_through_host_s'] = t
            if phase in ('out', 'back'):
                active = dict(leg=phase, start_host_s=t, end_host_s=None,
                              stopped_through_host_s=None, completed=False)
                trial['legs'][phase] = active
        elif kind == 'straight_leg_input' and active and active['end_host_s'] is None:
            if e.get('direction') == (1 if active['leg'] == 'out' else -1):
                active['start_host_s'] = t
        elif kind == 'auto_leg_end' and active and e.get('leg') == active['leg']:
            active.update(end_host_s=t, completed=True)
        elif kind in ('origin_realign_before', 'origin_realign_after') and trial and active and active['leg'] == 'back':
            key = 'before' if kind == 'origin_realign_before' else 'after'
            trial.setdefault('origin_realign', {})[key] = {k: v for k, v in e.items() if k not in ('event', 'trial')}
            if key == 'before':
                active['stopped_through_host_s'] = t
        elif kind == 'return_done' and active and trial.get('return_only') and active['end_host_s'] is not None:
            active.update(stopped_through_host_s=t, completed=True)
        elif kind == 'straight_end':
            if trial:
                trial['stop_reason'] = e.get('reason')
            if active:
                if active['end_host_s'] is None:
                    active['end_host_s'] = t
                if active['stopped_through_host_s'] is None:
                    active['stopped_through_host_s'] = t
                active = None
    return trials, power_at


def projected(series, reference, unavailable_reason=None):
    result = Series([(t, reference.project(p) if p and reference else None) for t, p in series.samples],
                    series.gap, unavailable_reason)
    result.untimed = series.untimed
    return result


WALL_ANCHOR_WINDOW_S = 0.5
WALL_ANCHOR_MIN_SCANS = 3
WALL_ANCHOR_DISTANCE_M = 0.025
WALL_ANCHOR_NORMAL_DEG = 3.0
WALL_TRACK_NORMAL_DEG = 15.0
WALL_TRACK_DISTANCE_PAD_M = 0.03
WALL_TRACK_DISTANCE_RATE_M_S = 1.0


@dataclass(frozen=True)
class RightWallAnchor:
    stamp_s: float
    distance_m: float
    normal_deg: float
    sample_count: int
    inlier_count: int
    last_inlier_s: float


def wall_anchor(walls, cutoff, start=None):
    """Estimate the wall from a contiguous stationary window before motion."""
    if cutoff is None:
        return None
    window = cutoff - WALL_ANCHOR_WINDOW_S
    if start is not None:
        window = max(window, start)
    rows = walls.between(window, cutoff)
    fits = [(t, reading) for t, reading in rows if reading is not None]
    if len(fits) < WALL_ANCHOR_MIN_SCANS:
        return None
    distance = median(reading[0] for _, reading in fits)
    normal = median(reading[1] for _, reading in fits)
    inliers = [(t, reading) for t, reading in fits if abs(reading[0] - distance) <= WALL_ANCHOR_DISTANCE_M
               and abs(reading[1] - normal) <= WALL_ANCHOR_NORMAL_DEG]
    if len(inliers) < WALL_ANCHOR_MIN_SCANS or 2 * len(inliers) <= len(rows):
        return None
    stamps = [t for t, _ in inliers]
    if cutoff - stamps[-1] > walls.gap or any(b - a > walls.gap for a, b in zip(stamps, stamps[1:])):
        return None
    return RightWallAnchor(median(stamps), median(reading[0] for _, reading in inliers),
                           median(reading[1] for _, reading in inliers), len(rows), len(inliers), stamps[-1])


def wall_distance(walls, anchor, *, begin, verified_spans=(), separate_capture=False):
    """Track the original right-wall fit, keeping losses invalid until explicitly verified."""
    rows, exclusions = [], {}
    last = ((anchor.last_inlier_s, anchor.distance_m)
            if anchor is not None and not separate_capture else None)
    for stamp, reading in walls.samples:
        if begin is not None and stamp <= begin:
            continue
        verified = any(a <= stamp <= b for a, b in verified_spans)
        reason = None
        if anchor is None:
            reason = 'right_wall_reference_unavailable'
        elif reading is None:
            reason = 'right_wall_fit_missing'
        else:
            distance, normal = reading
            if abs(wrap_deg(normal - anchor.normal_deg)) > WALL_TRACK_NORMAL_DEG:
                reason = 'right_wall_normal_changed'
            elif last is None and not verified:
                reason = 'right_wall_match_unverified'
            elif last is not None and not verified:
                elapsed = stamp - last[0]
                if elapsed > walls.gap:
                    reason = 'right_wall_gap_unverified'
                elif abs(distance - last[1]) > WALL_TRACK_DISTANCE_PAD_M + WALL_TRACK_DISTANCE_RATE_M_S * elapsed:
                    reason = 'right_wall_distance_discontinuity'
        if reason is None:
            rows.append((stamp, (None, 1000 * (distance - anchor.distance_m),
                                 wrap_deg(anchor.normal_deg - normal))))
            last = (stamp, distance)
        else:
            rows.append((stamp, None))
            exclusions[stamp] = reason
            last = None
    result = Series(rows, walls.gap, 'right_wall_reference_unavailable' if anchor is None else None)
    result.untimed = walls.untimed
    result.exclusions = exclusions
    return result


def wall_projected(walls, f405, anchor, *, observed=None):
    rows = []
    if anchor:
        d0, normal0 = anchor
        nx, ny = math.cos(math.radians(normal0)), math.sin(math.radians(normal0))
    for t, reading in walls.samples:
        along = f405.at(t)
        if reading is None or anchor is None or (observed is not None and observed.at(t) is None):
            rows.append((t, None))
            continue
        d, normal = reading
        # d0 - d = n dot displacement. Along-wall translation is unobservable,
        # so use F405 x only to remove the projection of motion on a slanted wall.
        lateral = (1000 * (d0 - d) - nx * along[0]) / ny if along else None
        rows.append((t, (None, lateral, wrap_deg(normal0 - normal))))
    reason = 'reference_unavailable' if walls.samples and anchor is None else None
    result = Series(rows, walls.gap, reason)
    result.untimed = walls.untimed
    return result


def stats(values):
    if not values:
        return dict(max_abs=None, rms=None, p95_abs=None)
    absolute = sorted(map(abs, values))
    return dict(max_abs=absolute[-1], rms=math.sqrt(sum(x * x for x in absolute) / len(absolute)),
                p95_abs=absolute[math.ceil(0.95 * len(absolute)) - 1])


def endpoint(series, time):
    value = series.at(time)
    if value is not None:
        return time, value
    stamp, value = series.before(time)
    if stamp is not None and time - stamp <= series.gap:
        return stamp, value
    return None, None


def settled(series, end, stopped_through, sparse=False):
    if not stopped_through or stopped_through <= end:
        return None, None
    # AMCL emits on motion. Preserve the timestamp of its last update in the dwell.
    if sparse:
        stamp, row = series.before(stopped_through)
        return (stamp, row) if stamp is not None and stamp >= end else (None, None)
    sample = [(t, v) for t, v in series.between(max(end, stopped_through - 0.5), stopped_through) if v is not None]
    if not sample or stopped_through - sample[-1][0] > series.gap:
        return None, None
    angles = [v[2] for _, v in sample if v[2] is not None]
    x = [v[0] for _, v in sample if v[0] is not None]
    y = [v[1] for _, v in sample if v[1] is not None]
    heading = wrap_deg(angles[0] + median(wrap_deg(a - angles[0]) for a in angles)) if angles else None
    return (median(t for t, _ in sample), (median(x) if x else None, median(y) if y else None, heading))


def wall_settled(series, end, stop):
    if stop is None or stop <= end:
        return None, None
    # Only the observed suffix can estimate the final stopped state.
    last, value = series.before(stop)
    if value is None or stop - last > series.gap:
        return None, None
    start = max(end, stop - WALL_ANCHOR_WINDOW_S)
    if last < start:
        return None, None
    for stamp, sample in reversed(series.between(start, stop)):
        if sample is None:
            break
        if last - stamp > series.gap:
            break
        last = stamp
    return settled(series, last, stop) if last < stop else (last, value)


def endpoint_fields(stamp, sample, target):
    x, y, heading = sample or (None, None, None)
    return dict(sample_host_s=stamp, along_mm=x, lateral_mm=y, heading_deg=heading,
                along_error_mm=x - target if x is not None else None,
                position_error_mm=math.hypot(x - target, y) if x is not None and y is not None else None)


def metrics(series, leg, target, sparse, strict_settled=False):
    a, b = leg['start_host_s'], leg['end_host_s']
    rows = [v for _, v in series.between(a, b) if v is not None]
    lateral = stats([v[1] for v in rows if v[1] is not None])
    yaw = stats([v[2] for v in rows if v[2] is not None])
    stamp, pose = endpoint(series, b)
    final = endpoint_fields(stamp, pose, target)
    stop = leg['stopped_through_host_s']
    stop_stamp, stop_pose = (wall_settled(series, b, stop) if strict_settled else settled(series, b, stop, sparse))
    lateral_series = Series([(t, v if v and v[1] is not None else None)
                             for t, v in series.samples], series.gap, series.unavailable_reason)
    lateral_series.untimed = series.untimed
    lateral_series.exclusions = series.exclusions
    return dict(max_abs_lateral_mm=lateral['max_abs'], rms_lateral_mm=lateral['rms'],
                p95_abs_lateral_mm=lateral['p95_abs'], max_abs_heading_deg=yaw['max_abs'],
                rms_heading_deg=yaw['rms'],
                final_heading_deg=final['heading_deg'], endpoint=final,
                settled_endpoint=endpoint_fields(stop_stamp, stop_pose, target),
                lateral_coverage=lateral_series.coverage(a, b),
                coverage=series.coverage(a, b),
                settled_coverage=series.coverage(max(b, stop - 0.5), stop) if stop is not None and stop > b else None)


def feature_counts(series, start, stop):
    scans = series.between(start, stop)
    return dict(scans=len(scans),
                accepted=dict(Counter(name for _, names in scans for name in sorted(names))))


def motion_metrics(series, start, end, translation_mps, rotation_degps):
    states = {
        (False, False): 'stationary',
        (True, False): 'translation',
        (False, True): 'rotation',
        (True, True): 'combined',
    }
    counts = dict.fromkeys(states.values(), 0)
    lateral, yaw_rate = [], []
    for _, speed in series.between(start, end):
        if speed is None:
            continue
        vx, vy, yaw = speed
        translating = math.hypot(vx, vy) >= translation_mps
        turning = abs(yaw) >= rotation_degps
        counts[states[translating, turning]] += 1
        if translating:
            lateral.append(abs(vy))
            yaw_rate.append(abs(yaw))
    return dict(sample_counts=counts, coverage=series.coverage(start, end),
                translating_max_abs_vy_mps=max(lateral, default=None),
                translating_max_abs_yaw_rate_degps=max(yaw_rate, default=None))


def straight_evaluation(trial, front_registered, amcl_requested):
    """Select the observation for each axis while keeping endpoint times visible."""
    stages = []
    for stage, leg_name, is_settled in (
        ('outbound', 'out', False),
        ('turnaround', 'out', True),
        ('return', 'back', False),
        ('return_settled', 'back', True),
    ):
        if ((leg_name == 'back' and trial['outbound_only']) or
                (leg_name == 'out' and trial.get('return_only'))):
            continue
        leg = trial['legs'].get(leg_name, {})
        sources = leg.get('sources', {})
        target = StraightReference.endpoint(leg_name, trial['leg_m'])
        start, end = leg.get('start_host_s'), leg.get('end_host_s')
        endpoint_key = 'endpoint'
        if is_settled:
            dwell_end = leg.get('stopped_through_host_s')
            start = max(end, dwell_end - 0.5) if end is not None and dwell_end is not None else None
            end = dwell_end
            endpoint_key = 'settled_endpoint'
        completed = leg.get('completed', False)
        if not leg:
            status = 'not_started'
        elif end is None or start is None or end < start or (is_settled and end == start):
            status = 'stage_unavailable'
        elif not completed:
            status = 'leg_incomplete'
        else:
            status = 'complete'
        row = dict(stage=stage, status=status, start_host_s=start, end_host_s=end, target_along_mm=target)
        for field, source, axis in (
            ('forward', 'f405', 'along_mm'),
            ('relative_yaw', 'f405', 'heading_deg'),
            ('lateral', 'lidar', 'lateral_mm'),
            ('f405_lateral_reference', 'f405', 'lateral_mm'),
            ('wall_yaw', 'lidar', 'heading_deg'),
            ('front_forward', 'lidar_front', 'along_mm'),
        ):
            result = sources.get(source, {})
            point = result.get(endpoint_key, {}) if not is_settled or status == 'complete' else {}
            value = point.get(axis)
            if value is not None:
                observation_status = 'observed'
            elif source == 'lidar_front' and not front_registered:
                observation_status = 'front_profile_not_configured'
            elif not point:
                observation_status = 'stage_unavailable'
            elif source == 'lidar' and trial['reference']['lidar_origin'] is None:
                observation_status = 'right_wall_reference_unavailable'
            else:
                observation_status = 'observation_unavailable'
            observation = dict(source=source, value=value,
                               unit='deg' if axis == 'heading_deg' else 'mm',
                               sample_host_s=point.get('sample_host_s') if value is not None else None,
                               status=observation_status)
            if axis == 'along_mm':
                observation['error_mm'] = point.get('along_error_mm')
            if not is_settled:
                coverage_key = 'lateral_coverage' if axis == 'lateral_mm' else 'coverage'
                observation['coverage'] = result.get(coverage_key)
                if axis == 'lateral_mm':
                    observation['max_abs_mm'] = result.get('max_abs_lateral_mm')
                    observation['rms_mm'] = result.get('rms_lateral_mm')
                if axis == 'heading_deg':
                    observation['max_abs_deg'] = result.get('max_abs_heading_deg')
                    observation['rms_deg'] = result.get('rms_heading_deg')
            elif source in ('lidar_front', 'lidar'):
                observation['coverage'] = result.get('settled_coverage')
            row[field] = observation
        if amcl_requested:
            comparison = sources.get('amcl', {}).get(endpoint_key) if not is_settled or status == 'complete' else None
            row['amcl_comparison'] = comparison
        stages.append(row)
    return dict(trial=trial['trial'], name=trial['name'], stages=stages)


def pair_metrics(sources, a, b):
    result = {}
    times = [a + i / 20 for i in range(math.floor((b - a) * 20) + 1)]
    for (name_a, sa), (name_b, sb) in combinations(sources.items(), 2):
        differences = [[], [], []]
        for t in times:
            va, vb = sa.at(t), sb.at(t)
            if va is None or vb is None:
                continue
            for j, (x, y) in enumerate(zip(va, vb)):
                if x is not None and y is not None:
                    differences[j].append(wrap_deg(x - y) if j == 2 else x - y)
        row = {}
        for field, values in zip(('along_mm', 'lateral_mm', 'heading_deg'), differences):
            row[field] = dict(**stats(values), paired_count=len(values),
                              grid_count=len(times), mean_signed=sum(values) / len(values) if values else None)
        result[f'{name_a}_minus_{name_b}'] = row
    return result


def stationary_displacement(power_at, final_leg, raw_f405, amcl, walls, verified_spans):
    if power_at is None or not final_leg or not final_leg['completed']:
        return {}
    end, stop = final_leg['end_host_s'], final_leg['stopped_through_host_s']
    result = {}
    for name, source in (('f405', raw_f405), ('amcl', amcl)):
        start_stamp, start = source.before(power_at)
        row = dict(start_sample_host_s=start_stamp, end_sample_host_s=None, along_mm=None, lateral_mm=None, heading_deg=None)
        usable_start = start is not None and (name == 'amcl' or power_at - start_stamp <= source.gap)
        if usable_start:
            course = projected(source, StraightReference(*start))
            stamp, pose = settled(course, end, stop, name == 'amcl')
            if pose:
                row.update(end_sample_host_s=stamp, along_mm=pose[0], lateral_mm=pose[1], heading_deg=pose[2])
        result[name] = row
    anchor = wall_anchor(walls, power_at)
    course = wall_distance(walls, anchor, begin=power_at, verified_spans=verified_spans)
    stamp, pose = wall_settled(course, end, stop)
    result['lidar'] = dict(
        start_sample_host_s=anchor.stamp_s if anchor else None, end_sample_host_s=stamp,
        anchor=asdict(anchor) if anchor else None, along_mm=None,
        lateral_mm=pose[1] if pose is not None else None, heading_deg=pose[2] if pose is not None else None,
        end_coverage=(course.coverage(max(end, stop - WALL_ANCHOR_WINDOW_S), stop)
                      if stop is not None and stop > end else None),
    )
    return result


def stationary_front(power_at, final_leg, initial_front_pose, scans, profile, mount, gap):
    row = dict(start_sample_host_s=None, end_sample_host_s=None, along_mm=None,
               lateral_mm=None, heading_deg=None, start_coverage=None, end_coverage=None)
    if power_at is None or not final_leg or not final_leg['completed']:
        return row
    stop = final_leg['stopped_through_host_s']
    if stop is None or stop <= final_leg['end_host_s']:
        return row

    windows = ((power_at - 0.5, power_at), (max(final_leg['end_host_s'], stop - 0.5), stop))
    estimates = []
    for key, (start, end) in zip(('start', 'end'), windows):
        series = front_projected(scans, profile, initial_front_pose, mount, gap, start - gap, end + gap)
        row[f'{key}_coverage'] = series.coverage(start, end)
        stamp, sample = settled(series, start, end)
        row[f'{key}_sample_host_s'] = stamp
        estimates.append(sample[0] if sample else None)
    if all(value is not None for value in estimates):
        row['along_mm'] = estimates[1] - estimates[0]
    return row


def evaluate(drive, lidar=None, amcl=None, mount=(0., 0.), mount_yaw=None,
             amcl_origin=None, f405_gap=0.10, amcl_gap=1.0, lidar_gap=0.15,
             lidar_front_profile=None, lidar_front_rx_delay=0.0,
             return_reference=None, return_reference_lidar=None, lidar_right_wall_verified_spans=(),
             motion_thresholds=(0.005, 0.5), fuse_lidar=False):
    if fuse_lidar:
        try:
            from straight_fusion import replay
        except ModuleNotFoundError as error:
            if error.name not in ('swerve_localization', 'numpy'):
                raise
            raise ValueError('fusion requires NumPy and swerve_localization on PYTHONPATH') from error
    if not all(number(g) is not None and g > 0 for g in (f405_gap, amcl_gap, lidar_gap)):
        raise ValueError('interpolation gaps must be positive and finite')
    if any(vector(a, b) is None or a > b for a, b in lidar_right_wall_verified_spans):
        raise ValueError('verified right-wall spans require finite ordered host timestamps')
    if vector(*motion_thresholds) is None or min(motion_thresholds) <= 0:
        raise ValueError('motion thresholds must be positive and finite')
    drive = Path(drive)
    motion_samples = []
    events, poses = drive_data(drive, motion_samples=motion_samples)
    standalone = any(event.get('event') in ('return_reference_ready', 'return_start') for event in events)
    if standalone != (return_reference is not None):
        raise ValueError('saved-origin return requires --return-reference' if standalone else
                         '--return-reference requires a saved-origin return log')
    if return_reference_lidar is not None and not standalone:
        raise ValueError('--return-reference-lidar requires a saved-origin return log')
    saved_origin = saved_generation = None
    original_power_at = None
    if standalone:
        saved = load_reference(return_reference)
        saved_time = next(number(row.get('t')) for row in jsonl(return_reference)
                          if row.get('event') == 'auto_origin')
        saved_origin = (saved_time, (saved.x_m, saved.y_m, saved.yaw_deg))
        saved_generation = saved.generation
        original_power_at = next((number(row.get('t')) for row in jsonl(return_reference)
                                  if row.get('event') == 'straight_power_requested'), None)
    trials, power_at = phases(events, saved_origin)
    if not trials:
        raise ValueError('no automatic straight trial in the drive log')
    lidar = lidar_path(drive, lidar)
    walls = Series(lidar_data(lidar, 'wall0', mount, mount_yaw), lidar_gap)
    reference_walls = (Series(lidar_data(return_reference_lidar, 'wall0', mount, mount_yaw), lidar_gap)
                       if standalone else walls)
    front = FrontProfile.load(lidar_front_profile) if lidar_front_profile is not None else None
    if number(lidar_front_rx_delay) is None or lidar_front_rx_delay < 0:
        raise ValueError('front LiDAR receive delay must be finite and nonnegative')
    scans = list(front_scans(lidar, front, mount_yaw, lidar_front_rx_delay)) if front else []
    amcl_requested = amcl is not None
    amcl = Series(amcl_data(amcl), amcl_gap)
    all_odom = Series([(t, (pose, generation)) for t, pose, generation in poses], f405_gap)
    first_origin_t = trials[0]['origin'][0]
    initial_odom = initial_front_pose = initial_front_frame = final_leg = None
    for trial in trials:
        origin_t, origin = trial['origin']
        if standalone:
            # Converted runlogs carry generation components as CSV strings.
            generation = next((g for _, p, g in poses if p is not None and
                               tuple(map(str, g)) == tuple(map(str, saved_generation))), None)
            if generation is None:
                raise ValueError('return F405 data does not match the saved ODOM generation')
        else:
            generation_t, data = all_odom.before(origin_t)
            generation = data[1] if (data and data[0] is not None and all(g is not None for g in data[1])
                                     and origin_t - generation_t <= f405_gap) else None
        odom = Series([(t, p if generation is not None and g == generation else None) for t, p, g in poses], f405_gap)
        motion = Series([(t, speed if generation is not None and g == generation else None)
                         for t, speed, g in motion_samples], f405_gap)
        if initial_odom is None:
            initial_odom = odom
        f405 = projected(odom, StraightReference(*origin),
                         'reference_unavailable' if generation is None and poses else None)
        if standalone:
            start = next((e for e in events if e.get('event') == 'return_start'), None)
            expected = vector(start.get('x_m'), start.get('y_m')) if start else None
            actual = endpoint(f405, start['t'])[1] if start else None
            if expected is None or actual is None:
                raise ValueError('cannot verify the supplied origin against return_start and timed F405 data')
            # The runner waits for a stop before return_start. Check XY only
            # because its emitted yaw can include a wall correction.
            if math.hypot(actual[0] - 1000 * expected[0], actual[1] - 1000 * expected[1]) > 10:
                raise ValueError('supplied origin does not match the F405 position recorded at return_start')
        amcl_t, amcl_start = amcl.before(origin_t) if not standalone else (None, None)
        if amcl_origin is not None:
            amcl_t, amcl_start = None, amcl_origin
        amcl_age = origin_t - amcl_t if amcl_t is not None else None
        amcl_stale = amcl_age is not None and amcl_age > amcl_gap
        # The initial anchor precedes power-on when that event is available.
        wall_cutoff = original_power_at if standalone else power_at if origin_t == first_origin_t else None
        if wall_cutoff is None or wall_cutoff > origin_t:
            wall_cutoff = origin_t
        wall_reference = wall_anchor(reference_walls, wall_cutoff)
        wall_start = (wall_reference.distance_m, wall_reference.normal_deg) if wall_reference else None
        wall_course = wall_distance(walls, wall_reference, begin=None if standalone else wall_cutoff,
                                    verified_spans=lidar_right_wall_verified_spans, separate_capture=standalone)
        amcl_reference = StraightReference(*amcl_start) if amcl_start and not amcl_stale else None
        amcl_reason = 'reference_unavailable' if amcl.samples and amcl_reference is None else None
        sources = dict(f405=f405, amcl=projected(amcl, amcl_reference, amcl_reason),
                       lidar=wall_course,
                       lidar_projected_reference=wall_projected(walls, f405, wall_start, observed=wall_course))
        trial['reference'] = dict(kind='straight', origin_host_s=origin_t, f405_origin=origin, f405_generation=generation,
                                  amcl_origin=amcl_start, amcl_origin_sample_host_s=amcl_t,
                                  amcl_origin_age_s=amcl_age, amcl_origin_stale=amcl_stale,
                                  lidar_origin=wall_start,
                                  lidar_origin_sample_host_s=wall_reference.stamp_s if wall_reference else None,
                                  lidar_right_wall_anchor=asdict(wall_reference) if wall_reference else None)
        fusion_profile = None
        if front:
            frame = (origin, generation)
            if initial_front_pose is None:
                initial_front_pose, initial_front_frame = f405, frame
            if generation is not None and frame == initial_front_frame:
                fusion_profile = front
                beginning = min(leg['start_host_s'] for leg in trial['legs'].values()) if standalone else origin_t
                end = max([beginning] + [t for leg in trial['legs'].values()
                                       for t in (leg['end_host_s'], leg['stopped_through_host_s'])
                                       if t is not None])
                sources['lidar_front'] = front_projected(scans, front, f405, mount, lidar_gap,
                                                         beginning - lidar_gap, end + lidar_gap)
            else:
                sources['lidar_front'] = Series([], lidar_gap, 'reference_unavailable')
        if fuse_lidar:
            observations = {t - lidar_front_rx_delay: (value, None) for t, value in wall_course.samples}
            if fusion_profile:
                for stamp, geometry, encoded in scans:
                    if stamp is not None:
                        wall, _ = observations.get(stamp, (None, None))
                        observations[stamp] = (wall, (geometry, encoded))
            start = min(leg['start_host_s'] for leg in trial['legs'].values()) if standalone else origin_t
            end = max([start] + [t for leg in trial['legs'].values()
                                 for t in (leg['end_host_s'], leg['stopped_through_host_s'])
                                 if t is not None])
            normal = math.radians(wall_reference.normal_deg) if wall_reference else None
            rows = list(replay(f405.samples, observations, start=start, end=end + f405_gap,
                               gap=f405_gap, generation=generation, wall_normal=normal,
                               profile=fusion_profile, mount=mount))
            sources['fused'] = Series([(t, pose) for t, pose, _ in rows], f405_gap)
            scan_updates = Series([(t, features) for t, _, features in rows if features is not None], lidar_gap)
        del trial['origin']
        for name, leg in trial['legs'].items():
            final_leg = leg
            a, b = leg['start_host_s'], leg['end_host_s']
            if b is None or b < a:
                leg.update(sources={}, differences={})
                continue
            target = StraightReference.endpoint(name, trial['leg_m'])
            leg['target_along_mm'] = target
            leg['f405_motion'] = motion_metrics(motion, a, b, *motion_thresholds)
            leg['sources'] = {key: metrics(source, leg, target, key == 'amcl',
                                           strict_settled=key in ('lidar', 'fused'))
                              for key, source in sources.items()}
            if front:
                source = sources['lidar_front']
                front_metrics = leg['sources']['lidar_front']
                front_metrics['along_coverage'] = front_metrics['coverage']
                front_metrics['settled_coverage'] = (
                    source.coverage(max(b, leg['stopped_through_host_s'] - 0.5), leg['stopped_through_host_s'])
                    if leg['stopped_through_host_s'] is not None and leg['stopped_through_host_s'] > b
                    else None)
            if fuse_lidar:
                stop = leg['stopped_through_host_s']
                leg['sources']['fused']['lidar_updates'] = feature_counts(scan_updates, a, b)
                leg['sources']['fused']['settled_lidar_updates'] = (
                    feature_counts(scan_updates, max(b, stop - 0.5), stop) if stop is not None and stop > b else None)
            leg['differences'] = pair_metrics({key: value for key, value in sources.items()
                                               if key != 'lidar_projected_reference'}, a, b)
        required = ('back',) if standalone else ('out',) if trial['outbound_only'] else ('out', 'back')
        trial['completed'] = all(trial['legs'].get(name, {}).get('completed', False) for name in required)
    report = dict(schema_version=2, trials=trials,
                straight_evaluation=[straight_evaluation(trial, front is not None, amcl_requested)
                                     for trial in trials],
                stationary_displacement=stationary_displacement(power_at, final_leg, initial_odom, amcl, walls,
                                                                lidar_right_wall_verified_spans),
                method=dict(
                    clock='host monotonic seconds; F405 and LiDAR receive times; live AMCL receive minus reported age; replay AMCL matched host_s',
                    coordinates='start body: positive along forward, lateral left, heading counterclockwise; reverse retains start heading',
                    reference=(
                        'Logged auto_origin and accepted leg_m. A separate saved-origin return uses the supplied '
                        'original auto_origin, its F405 generation, and any supplied original wall capture. '
                        'AMCL needs an explicit original origin for separate returns. Otherwise it uses the latest '
                        'estimate at/before auto_origin within its gap limit, or an explicit origin.'
                    ),
                    lidar=dict(
                        lateral='right wall wall0 fitted perpendicular distance minus stationary anchor distance, '
                                'in mm; positive when moving away from the right wall (left for right-parallel travel)',
                        anchor_window_s=WALL_ANCHOR_WINDOW_S,
                        anchor_min_scans=WALL_ANCHOR_MIN_SCANS,
                        anchor_inlier_distance_m=WALL_ANCHOR_DISTANCE_M,
                        anchor_inlier_normal_deg=WALL_ANCHOR_NORMAL_DEG,
                        anchor='Initial stationary pre-power window, or pre-origin when no power event is logged. '
                               'A later newly logged origin uses its own pre-origin window. '
                               'Median fit distance and normal from a contiguous majority of inliers.',
                        max_normal_change_deg=WALL_TRACK_NORMAL_DEG,
                        continuity_distance_pad_m=WALL_TRACK_DISTANCE_PAD_M,
                        continuity_distance_rate_m_s=WALL_TRACK_DISTANCE_RATE_M_S,
                        continuity='Consecutive fits must pass distance, normal and time-gap checks. '
                                   'Missing or changed fits invalidate the match until a verified span. '
                                   'Fit continuity cannot establish a physical wall ID. Verified spans attest '
                                   'to the same or a verified parallel reference at its original offset.',
                        verified_spans_host_s=lidar_right_wall_verified_spans,
                        projected_reference='Legacy wall-plane projection uses F405 along to remove wall slant '
                                            'and is reported only as lidar_projected_reference.',
                    ),
                    lidar_mount_xy_m=mount, lidar_mount_yaw_override_deg=mount_yaw,
                    max_interpolation_gap_s=dict(f405=f405_gap, amcl=amcl_gap, lidar=lidar_gap),
                    differences_grid_hz=20,
                    f405_motion=dict(translation_threshold_mps=motion_thresholds[0],
                                     rotation_threshold_degps=motion_thresholds[1],
                                     axes='instantaneous body-frame F405 velocity and yaw rate',
                                     scope='diagnostic per-sample labels; peaks include all translating samples'),
                    straight_evaluation=(
                        'Outbound and return use leg end samples. Turnaround and return_settled use stopped windows '
                        'of completed legs. Errors are signed relative to the commanded leg endpoint. F405 provides '
                        'forward and relative yaw, with its lateral estimate shown for reference. '
                        'Wall0 provides lateral as the direct change in right-wall distance, '
                        'and yaw relative to the original wall normal. The registered '
                        'front feature independently cross-checks forward displacement using F405 lateral/yaw for geometry. '
                        'No source substitution is made. AMCL is a comparison when supplied.'
                    ),
                    scope='sensor estimates and inter-source disagreement; independently measured floor values are separate',
                ))

    if fuse_lidar:
        report['method']['fused'] = dict(
            estimator='course SE(2) EKF, F405 pose increments and separately gated LiDAR features',
            right_wall='distance along the anchored normal near the origin; normal-angle change is a fit gate',
            front='matching registered transverse bands with fused lateral and F405 yaw',
            lidar_rx_delay_s=lidar_front_rx_delay,
            scope='offline estimate; without accepted features the pose advances by F405 prediction',
        )
    if front:
        report['stationary_displacement']['lidar_front'] = stationary_front(
            power_at, final_leg, initial_front_pose, scans, front, mount, lidar_gap)
        report['method']['lidar_front'] = dict(
            **front.metadata(), rx_delay_s=lidar_front_rx_delay,
            coordinates='registered transverse profile in first trial start-body axes; requires the same frame on later trials',
            correction='F405 lateral and yaw with LiDAR mount XY/yaw; no F405 along input',
            coverage='at least two disjoint bands with agreeing median shift; gaps use LiDAR series limits',
            stationary='medians in the 0.5 s pre-power and final dwell windows, both in first trial start-body axes',
        )
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('drive', help='drive JSONL or converted runlog directory')
    parser.add_argument('--lidar', help='lidar_wall_capture JSONL (default: converted runlog lidar_raw when present)')
    parser.add_argument('--amcl', help='live or replay AMCL JSONL on the drive host clock')
    parser.add_argument('--amcl-origin', type=float, nargs=3, metavar=('X_M', 'Y_M', 'YAW_DEG'))
    parser.add_argument('--return-reference', help='original raw drive/reference JSONL for a separate saved-origin return')
    parser.add_argument('--return-reference-lidar', help='original LiDAR JSONL for anchoring a separate return to the same right wall')
    parser.add_argument('--lidar-right-wall-verified-span', nargs=2, type=float, action='append', default=[],
                        metavar=('START_S', 'END_S'),
                        help='attest that wall0 within this host-time span is the original right-wall reference; repeatable')
    parser.add_argument('--lidar-mount-xy', type=float, nargs=2, default=(0., 0.), metavar=('X_M', 'Y_M'))
    parser.add_argument('--lidar-mount-yaw-deg', type=float, help='override capture metadata')
    parser.add_argument('--amcl-gap-s', type=float, default=1.0, help='maximum AMCL interpolation and origin age in seconds (default: 1.0)')
    parser.add_argument('--motion-thresholds', type=float, nargs=2, metavar=('MPS', 'DEGPS'), default=(0.005, 0.5),
                        help='F405 translation and rotation thresholds for diagnostics (default: 0.005 m/s and 0.5 deg/s)')
    parser.add_argument('--lidar-front-profile', help='registered transverse front-feature JSON profile; opt in to offline along matching')
    parser.add_argument('--fuse-lidar', action='store_true', help='report the offline fused F405 and LiDAR pose')
    parser.add_argument('--lidar-front-rx-delay-s', type=float, default=0.0,
                        help='subtract a measured receive delay for front matching and fused LiDAR inputs')
    parser.add_argument('--output', help='write JSON here, creating parent directories')
    args = parser.parse_args(argv)
    try:
        if vector(*args.lidar_mount_xy) is None or (args.amcl_origin is not None and vector(*args.amcl_origin) is None):
            raise ValueError('mount and explicit origin must be finite')
        if args.lidar_mount_yaw_deg is not None and number(args.lidar_mount_yaw_deg) is None:
            raise ValueError('mount yaw must be finite')
        report = evaluate(args.drive, args.lidar, args.amcl, args.lidar_mount_xy, args.lidar_mount_yaw_deg,
                          args.amcl_origin, amcl_gap=args.amcl_gap_s,
                          lidar_front_profile=args.lidar_front_profile,
                          lidar_front_rx_delay=args.lidar_front_rx_delay_s,
                          return_reference=args.return_reference, return_reference_lidar=args.return_reference_lidar,
                          lidar_right_wall_verified_spans=args.lidar_right_wall_verified_span,
                          motion_thresholds=args.motion_thresholds, fuse_lidar=args.fuse_lidar)
        result = json.dumps(report, indent=2, allow_nan=False) + '\n'
        if args.output:
            path = Path(args.output)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('x') as stream:
                stream.write(result)
        else:
            print(result, end='')
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
