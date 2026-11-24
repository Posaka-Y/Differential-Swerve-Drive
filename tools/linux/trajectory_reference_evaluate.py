"""Score CSV v1 on its reference clock within one explicitly logged motion interval."""
import argparse
import csv
import json
import math
from pathlib import Path

from motion_primitives import Sample
from trajectory_evaluate import Series, StraightReference, amcl_data, drive_data, number, wrap_deg


def load_reference(path):
    rows = []
    with open(path, newline='') as stream:
        reader = csv.reader(stream)
        if next(reader, None) != list(Sample._fields):
            raise ValueError('expected CSV v1 reference header')
        for line, fields in enumerate(reader, 2):
            if len(fields) != len(Sample._fields) or any(number(v) is None for v in fields):
                raise ValueError(f'invalid reference row {line}')
            row = Sample(*map(float, fields))
            if rows and row.t_s <= rows[-1].t_s:
                raise ValueError('reference times must strictly increase')
            rows.append(row)
    if len(rows) < 2 or any(rows[0]) or any(rows[-1][4:]):
        raise ValueError('expected local origin at t=0 and rest at both ends')
    return rows


def score(rows, series, start, stop):
    anchor_t, anchor = series.before(start)
    frame = (StraightReference(*anchor) if anchor and start-anchor_t <= series.gap else None)
    errors = []
    for r in rows:
        t = start + r.t_s
        if t > stop:
            break
        observation = series.at(t) if frame else None
        error = None
        if observation:
            x, y, yaw = frame.project(observation)
            error = dict(x_mm=x-1000*r.x_m, y_mm=y-1000*r.y_m,
                         heading_deg=wrap_deg(yaw-math.degrees(r.yaw_rad)))
        errors.append(dict(t_s=r.t_s, error=error))
    valid = [row['error'] for row in errors if row['error'] is not None]
    return dict(origin_sample_host_s=anchor_t if frame else None, valid_count=len(valid),
                rms_position_mm=(math.sqrt(sum(e['x_mm']**2+e['y_mm']**2 for e in valid)/len(valid))
                                 if valid else None),
                endpoint=errors[-1]['error'] if errors[-1]['t_s'] == rows[-1].t_s else None,
                samples=errors)


def evaluate_reference(drive, reference, start, stop, amcl=None, amcl_gap=1.0):
    if not all(math.isfinite(v) for v in (start, stop, amcl_gap)) or stop <= start or amcl_gap <= 0:
        raise ValueError('expected finite start < stop and positive AMCL gap')
    rows = load_reference(reference)
    _, poses = drive_data(Path(drive))
    gap = .10
    timeline = Series([(t, (pose, gen)) for t, pose, gen in poses], gap)
    stamp, anchor = timeline.before(start)
    generation = (anchor[1] if anchor and anchor[0] and start-stamp <= gap
                  and all(v not in (None, '') for v in anchor[1]) else None)
    odom = Series([(t, p if generation and gen == generation else None)
                   for t, p, gen in poses], gap)
    return dict(schema_version=1, kind='reference_csv_v1', start_host_s=start,
                stop_host_s=stop, reference_duration_s=rows[-1].t_s,
                f405=score(rows, odom, start, stop),
                amcl_comparison=score(rows, Series(amcl_data(amcl), amcl_gap), start, stop))


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('drive')
    parser.add_argument('reference_csv')
    parser.add_argument('--start-host-s', type=float, required=True, help='logged first motion instant')
    parser.add_argument('--stop-host-s', type=float, required=True, help='actual end or first guard stop')
    parser.add_argument('--amcl')
    parser.add_argument('--amcl-gap-s', type=float, default=1.)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    try:
        report = evaluate_reference(args.drive, args.reference_csv, args.start_host_s,
                                    args.stop_host_s, args.amcl, args.amcl_gap_s)
        result = json.dumps(report, indent=2, allow_nan=False) + '\n'
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open('x') as stream:
                stream.write(result)
        else:
            print(result, end='')
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    return 0
