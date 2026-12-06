"""Update two nominal corridor faces with independently surveyed normal offsets."""
import argparse
import json
from pathlib import Path

import numpy as np

if __package__:
    from .range_calibration import RangeCalibration
else:
    from range_calibration import RangeCalibration


def build_map(edges, names, faces, stations, checks=()):
    edges = np.asarray(edges, dtype=float)
    names = list(names)
    if (edges.shape != (len(names), 4) or not np.isfinite(edges).all() or
            any(not isinstance(n, str) or not n for n in names) or
            len(faces) != 2 or len(set(faces)) != 2 or not set(faces) <= set(names)):
        raise ValueError('Expected a named segment map with distinct low and high faces')
    if len(stations) < 2:
        raise ValueError('Need at least two survey stations')
    angle = stations[0]['normal_deg']
    normal = np.array([np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))])
    # Snap cardinal map axes so shared vertices remain exactly coincident.
    normal[abs(normal) < 1e-14] = 0.
    tangent = np.array([normal[1], -normal[0]])
    calibration = RangeCalibration.from_metadata(stations[0])

    def station(record):
        if not np.isclose((record['normal_deg']-angle+180) % 360-180, 0., atol=1e-8):
            raise ValueError('Survey normal directions differ')
        if RangeCalibration.from_metadata(record) != calibration:
            raise ValueError('Survey range corrections differ')
        xy = np.asarray(record['laser_map_xy_m'], dtype=float)
        lo, hi = record['low_offset_m'], record['high_offset_m']
        if xy.shape != (2,) or not np.isfinite([*xy, lo, hi]).all() or lo >= hi:
            raise ValueError('Invalid station position or opposing face offsets')
        return float(xy @ tangent), lo, hi

    samples = np.array(sorted(station(r) for r in stations))
    along = samples[:, 0]
    if np.any(np.diff(along) <= 1e-9):
        raise ValueError('Survey stations must be distinct along the corridor')
    nominal, spans = [], []
    for label in faces:
        pieces = edges[np.array(names) == label].reshape(-1, 2, 2)
        levels = pieces @ normal
        if np.ptp(levels) > 1e-8:
            raise ValueError('Nominal corridor faces must be straight and parallel')
        nominal.append(levels.mean())
        spans.append(np.sort(pieces @ tangent, axis=1))
    if nominal[0] >= nominal[1]:
        raise ValueError('Expected face names in low, high order')

    def on_face(x, side):
        return np.any((spans[side][:, 0]-1e-9 <= x) & (x <= spans[side][:, 1]+1e-9))

    for x in along:
        if not all(on_face(x, side) for side in range(2)):
            raise ValueError('Survey station outside named wall spans')

    def move(point):
        x = point @ tangent
        for side in range(2):
            if abs(point @ normal-nominal[side]) <= 1e-8 and on_face(x, side):
                offset = np.interp(x, along, samples[:, side+1])
                return point + (offset-point @ normal)*normal
        return point

    mapped, labels = [], []
    for edge, name in zip(edges, names):
        a, b = edge.reshape(2, 2)
        points = [a, b]
        if name in faces:
            x, y = a @ tangent, b @ tangent
            if abs(x-y) <= 1e-9:
                raise ValueError('Nominal wall piece must have positive length')
            interior = along[(along > min(x,y)+1e-9) & (along < max(x,y)-1e-9)]
            points[1:1] = [a+f*(b-a) for f in sorted((interior-x)/(y-x))]
        points = [move(pt) for pt in points]
        for first, last in zip(points, points[1:]):
            mapped.append(np.r_[first, last])
            labels.append(name)

    residuals = []
    for record in checks:
        x, lo, hi = station(record)
        if not along[0] <= x <= along[-1] or not all(on_face(x, side) for side in range(2)):
            raise ValueError('Check station outside surveyed wall coverage')
        errors = [1000*(np.interp(x, along, samples[:, i+1])-observed)
                  for i, observed in enumerate((lo, hi))]
        low_error, high_error = errors
        residuals.append(dict(along_m=x, low_error_mm=low_error, high_error_mm=high_error,
                              width_error_mm=high_error-low_error,
                              center_error_mm=(low_error+high_error)/2))
    return dict(edges=np.asarray(mapped), face_names=np.asarray(labels),
                survey_along_m=along, **calibration.metadata()), residuals


def check_coverage(along, checks):
    """Summarize check spacing and observed residuals inside each survey interval."""
    intervals = []
    for start, end in zip(along[:-1], along[1:]):
        inside = [r for r in checks if start < r['along_m'] < end]
        positions = sorted({start, end, *(r['along_m'] for r in inside)})
        gaps = np.diff(positions)
        i = int(np.argmax(gaps))
        worst = None
        for r in inside:
            for side in ('low', 'high'):
                value = r[side+'_error_mm']
                if worst is None or abs(value) > abs(worst['error_mm']):
                    worst = dict(along_m=r['along_m'], side=side, error_mm=value)
        intervals.append(dict(start_m=start, end_m=end, check_count=len(inside),
                              longest_gap_m=gaps[i], gap_start_m=positions[i],
                              gap_end_m=positions[i+1], worst_check=worst))
    return intervals


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path, help='Nominal NPZ with edges and face_names')
    parser.add_argument('output', type=Path)
    parser.add_argument('--faces', nargs=2, required=True, metavar=('LOW', 'HIGH'))
    parser.add_argument('--stations', nargs='+', required=True, type=Path)
    parser.add_argument('--check', nargs='+', type=Path, default=[])
    args = parser.parse_args()
    try:
        if set(p.resolve() for p in args.stations) & set(p.resolve() for p in args.check):
            raise ValueError('Check logs must be independent of fit logs')
        if args.output.resolve() in {p.resolve() for p in [args.base, *args.stations, *args.check]}:
            raise ValueError('Choose a separate output map')
        with np.load(args.base) as base:
            mapped, residuals = build_map(base['edges'], base['face_names'], args.faces,
                                          [json.loads(p.read_text()) for p in args.stations],
                                          [json.loads(p.read_text()) for p in args.check])
        with args.output.open('wb') as stream:
            np.savez_compressed(stream, **mapped)
    except (KeyError, ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(dict(segments=len(mapped['edges']), checks=residuals,
                          intervals=check_coverage(mapped['survey_along_m'], residuals)), allow_nan=False))
