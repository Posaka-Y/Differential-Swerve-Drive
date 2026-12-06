"""Check stationary jig placements against two externally tracked chassis markers."""
import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path


def chassis_center(a, b, marker_axis_deg, midpoint_xy_m):
    yaw = math.atan2(b[1]-a[1], b[0]-a[0]) - math.radians(marker_axis_deg)
    mx, my = midpoint_xy_m
    return ((a[0]+b[0])/2 - math.cos(yaw)*mx + math.sin(yaw)*my,
            (a[1]+b[1])/2 - math.sin(yaw)*mx - math.cos(yaw)*my)


def center_position_bound(point_mm, setup_mm, midpoint_xy_m, heading_bound_deg):
    chord_mm = 2000 * math.hypot(*midpoint_xy_m) * math.sin(math.radians(min(180., heading_bound_deg))/2)
    return point_mm + setup_mm + chord_mm


def assess(rows, baseline_m, point_bound_mm, target_deg, marker_axis_deg, axis_bound_deg,
           tolerance_deg=0.1, *, target_xy_m=None, midpoint_xy_m=None, center_setup_bound_mm=None):
    values = (baseline_m, point_bound_mm, target_deg, marker_axis_deg, axis_bound_deg, tolerance_deg)
    if not all(map(math.isfinite, values)) or min(point_bound_mm, axis_bound_deg) < 0:
        raise ValueError("Expected finite inputs and nonnegative uncertainty bounds")
    pair_bound = 0.002 * point_bound_mm
    if baseline_m <= pair_bound or not 0 < tolerance_deg < 180:
        raise ValueError("Marker baseline must exceed the combined position error bound")
    heading_bound = math.degrees(math.asin(pair_bound / baseline_m)) + axis_bound_deg
    center_inputs = (target_xy_m, midpoint_xy_m, center_setup_bound_mm)
    check_center = any(value is not None for value in center_inputs)
    if check_center:
        if any(value is None for value in center_inputs):
            raise ValueError("Center assessment requires target XY, marker midpoint XY and setup bound")
        if (len(target_xy_m) != 2 or len(midpoint_xy_m) != 2 or
                not all(map(math.isfinite, (*target_xy_m, *midpoint_xy_m, center_setup_bound_mm))) or
                center_setup_bound_mm < 0):
            raise ValueError("Invalid center geometry or setup bound")
        center_bound = center_position_bound(point_bound_mm, center_setup_bound_mm, midpoint_xy_m, heading_bound)
    center_errors = defaultdict(list)
    pairs = defaultdict(dict)
    for row in rows:
        placement, marker = row['placement'].strip(), row['marker'].strip()
        stamp, x, y = (float(row[key]) for key in ('host_s', 'map_x_m', 'map_y_m'))
        if not placement or marker not in ('A', 'B') or not all(map(math.isfinite, (stamp, x, y))):
            raise ValueError("Expected a placement, marker A or B, and finite time and coordinates")
        pair = pairs[placement, stamp]
        if marker in pair:
            raise ValueError(f"Duplicate marker {marker} at {placement}, {stamp}")
        pair[marker] = (x, y)

    by_placement = defaultdict(list)
    for (placement, stamp), pair in sorted(pairs.items()):
        if len(pair) != 2:
            raise ValueError(f"Missing simultaneous A/B measurement at {placement}, {stamp}")
        dx = pair['B'][0] - pair['A'][0]
        dy = pair['B'][1] - pair['A'][1]
        if abs(math.hypot(dx, dy) - baseline_m) > pair_bound + 1e-12:
            raise ValueError(f"Marker spacing outside supplied bounds at {placement}, {stamp}")
        error = math.remainder(math.degrees(math.atan2(dy, dx)) - marker_axis_deg - target_deg, 360)
        by_placement[placement].append(error)
        if check_center:
            cx, cy = chassis_center(pair['A'], pair['B'], marker_axis_deg, midpoint_xy_m)
            center_errors[placement].append(((cx-target_xy_m[0])*1000, (cy-target_xy_m[1])*1000))
    if len(by_placement) < 2:
        raise ValueError("Repeatability requires at least two separate placements")

    placements = []
    for label, errors in by_placement.items():
        # All frames of a placement measure the same fixed heading. No shrinkage
        # of the measurement bound with the number of frames is assumed.
        peak = max(map(abs, errors))
        lo = max(0., peak - heading_bound)
        hi = min(180., peak + heading_bound)
        status = 'within' if hi <= tolerance_deg else 'exceeds' if lo > tolerance_deg else 'unresolved'
        sin_sum = sum(math.sin(math.radians(e)) for e in errors)
        cos_sum = sum(math.cos(math.radians(e)) for e in errors)
        if math.hypot(sin_sum, cos_sum) < 1e-10 * len(errors):
            raise ValueError(f"Ambiguous stationary heading at placement {label}")
        mean = math.degrees(math.atan2(sin_sum, cos_sum))
        placements.append(dict(placement=label, frames=len(errors), mean_signed_error_deg=mean,
                               peak_measured_abs_error_deg=peak, lower_deg=lo, upper_deg=hi,
                               status=status))
        if check_center:
            vectors = center_errors[label]
            measured = max(math.hypot(*v) for v in vectors)
            mean_xy = [math.fsum(component)/len(vectors) for component in zip(*vectors)]
            lower, upper = max(0., measured - center_bound), measured + center_bound
            center_status = 'within' if upper <= 5. else 'exceeds' if lower > 5. else 'unresolved'
            placements[-1]['center'] = dict(peak_measured_mm=measured, lower_mm=lower, upper_mm=upper,
                                            mean_signed_map_xy_mm=mean_xy, status=center_status)
    means = [p['mean_signed_error_deg'] for p in placements]
    spread = max(abs(math.remainder(a-b, 360)) for a in means for b in means)
    statuses = {p['status'] for p in placements}
    status = 'exceeds' if 'exceeds' in statuses else 'unresolved' if 'unresolved' in statuses else 'within'
    report = dict(status=status, tolerance_deg=tolerance_deg, heading_bound_deg=heading_bound,
                max_pairwise_placement_difference_deg=spread, placements=placements)
    if check_center:
        statuses.update(p['center']['status'] for p in placements)
        report.update(center_bound_mm=center_bound, center_tolerance_mm=5.,
                      pose_status='exceeds' if 'exceeds' in statuses else
                                  'unresolved' if 'unresolved' in statuses else 'within')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('markers_csv', type=Path)
    parser.add_argument('--baseline-m', type=float, required=True, help='Known horizontal A-to-B separation')
    parser.add_argument('--point-bound-mm', type=float, required=True, help='Radial XY error bound per marker')
    parser.add_argument('--target-deg', type=float, required=True, help='Nominal chassis heading in map')
    parser.add_argument('--marker-axis-deg', type=float, required=True, help='A-to-B bearing in chassis frame')
    parser.add_argument('--axis-bound-deg', type=float, required=True, help='Combined bound on angular frame alignment')
    parser.add_argument('--target-xy-m', type=float, nargs=2, help='Target chassis center in map XY')
    parser.add_argument('--midpoint-xy-m', type=float, nargs=2, help='Marker midpoint relative to center in chassis XY')
    parser.add_argument('--center-setup-bound-mm', type=float, help='Combined radial bound on midpoint mounting and target registration')
    args = parser.parse_args()
    try:
        with args.markers_csv.open(newline='') as stream:
            report = assess(csv.DictReader(stream), args.baseline_m, args.point_bound_mm,
                            args.target_deg, args.marker_axis_deg, args.axis_bound_deg,
                            target_xy_m=args.target_xy_m, midpoint_xy_m=args.midpoint_xy_m,
                            center_setup_bound_mm=args.center_setup_bound_mm)
    except (KeyError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, allow_nan=False))
