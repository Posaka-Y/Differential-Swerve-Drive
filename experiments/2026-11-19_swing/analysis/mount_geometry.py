"""Read measured wheel positions/directions; bound pure-rotation rolling leverage.

No hardware access, calibration fitting or geometry/config modification.
Interval bounds include independent coordinate/direction extremes, not confidence
intervals. Common reference errors can be correlated between wheels; this tool
does not infer their effect on the combined odometry estimator.
"""
import argparse
import itertools
import json
import math
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
KEYS = ('x_mm', 'y_mm', 'x_bound_mm', 'y_bound_mm', 'rolling_angle_deg', 'angle_bound_deg')


def lever(x, y, angle):
    # v/omega=(-y,x); dot with rolling unit vector (cos a,sin a).
    return x * math.sin(angle) - y * math.cos(angle)


def interval(x, y, dx, dy, angle, da):
    """Exact box extrema: linear in coordinates, sinusoidal in direction."""
    lo, hi = angle - da, angle + da
    values = []
    for xx, yy in itertools.product((x - dx, x + dx), (y - dy, y + dy)):
        candidates = [lo, hi]
        # derivative xx*cos(a)+yy*sin(a)=0 at this angle modulo pi.
        critical = math.atan2(-xx, yy)
        start = math.ceil((lo - critical) / math.pi)
        end = math.floor((hi - critical) / math.pi)
        candidates.extend(critical + n * math.pi for n in range(start, end + 1))
        values.extend(lever(xx, yy, a) for a in candidates)
    return min(values), max(values)


def evaluate(data):
    result = {'status': 'incomplete', 'wheels': {}, 'missing': [],
              'limitations': __doc__, 'measured_geometry_complete': False,
              'motion_authorized': False}
    for name in ('J4', 'J6', 'J5'):
        row = data['wheels'][name]
        absent = [key for key in KEYS if row.get(key) is None]
        if absent:
            result['missing'].extend(name + '.' + key for key in absent)
            continue
        if any(isinstance(row[k], bool) or not isinstance(row[k], (int, float)) or not math.isfinite(row[k]) for k in KEYS):
            raise ValueError(f'{name}: all measured quantities must be finite numbers')
        if min(row['x_bound_mm'], row['y_bound_mm'], row['angle_bound_deg']) < 0:
            raise ValueError(f'{name}: bounds must be nonnegative')
        if row['angle_bound_deg'] > 180:
            raise ValueError(f'{name}: direction uncertainty exceeds a full angular interval')
        x, y = row['x_mm'], row['y_mm']
        a, da = math.radians(row['rolling_angle_deg']), math.radians(row['angle_bound_deg'])
        h = lever(x, y, a)
        low, high = interval(x, y, row['x_bound_mm'], row['y_bound_mm'], a, da)
        uncertainty = max(abs(low - h), abs(high - h))
        result['wheels'][name] = {
            'signed_lever_mm_algebraic_convention': h,
            'lever_interval_mm': [low, high], 'max_deviation_from_nominal_mm': uncertainty,
            'relative_lever_bound': uncertainty / abs(h) if h else None,
            'rolling_displacement_interval_mm_for_25deg': [v * math.radians(25) for v in (low, high)]}
    if not result['missing']:
        result['status'] = 'geometry evaluated; physical checks and trial design remain separate'
        result['measured_geometry_complete'] = True
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--measurements', type=Path, default=BASE / 'config/fixture-mount-measurements-400mm-20261118.json')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = evaluate(json.loads(args.measurements.read_text(encoding='utf-8')))
    if args.output:
        with args.output.open('x', encoding='utf-8') as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
