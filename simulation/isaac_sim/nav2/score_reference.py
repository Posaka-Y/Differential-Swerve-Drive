"""Score map position at F405 receipts against an independently synchronized XY track."""
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tools.localization.core import Localizer, predict_odom_pose

from calibrate_lidar import rotation


def paired_center_track(rows, marker_coordinates, reference_bounds=None, setup_bounds=None):
    """Reconstruct chassis centers from independent simultaneous map-frame A/B observations."""
    from tools.odom.check_jig_heading import chassis_center, center_position_bound

    markers = np.asarray(marker_coordinates, dtype=float).reshape(2, 2)
    delta = markers[1]-markers[0]
    baseline = np.linalg.norm(delta)
    if not np.isfinite(markers).all() or baseline == 0:
        raise ValueError('Expected distinct finite chassis marker positions')
    midpoint = markers.mean(axis=0)
    axis_deg = np.rad2deg(np.arctan2(delta[1], delta[0]))
    bounds = None
    if reference_bounds is not None or setup_bounds is not None:
        if reference_bounds is None or setup_bounds is None:
            raise ValueError('Bounded center scoring needs point, clock, speed and mounting bounds')
        point, clock, speed = reference_bounds
        setup_mm, axis_bound = setup_bounds
        values = [point, clock, speed, setup_mm, axis_bound]
        if not np.isfinite(values).all() or min(values) < 0 or .002*point >= baseline:
            raise ValueError('Invalid pair uncertainty or marker baseline')
        yaw_bound = axis_bound + np.rad2deg(np.arcsin(.002*point/baseline))
        bounds = (center_position_bound(point, setup_mm, midpoint, yaw_bound), clock, speed)

    pairs = {}
    for row in rows:
        name = row['marker'].strip()
        stamp, x, y = (float(row[k]) for k in ('host_s','map_x_m','map_y_m'))
        if name not in ('A','B') or not np.isfinite([stamp,x,y]).all():
            raise ValueError('Expected finite timestamp and coordinates for marker A or B')
        pair = pairs.setdefault(stamp, {})
        if name in pair:
            raise ValueError(f'Duplicate {name} observation at {stamp}')
        pair[name] = (x,y)

    track = []
    for stamp, pair in sorted(pairs.items()):
        if len(pair) != 2:
            continue
        distance = np.linalg.norm(np.subtract(pair['A'], pair['B']))
        if distance == 0 or (bounds and abs(distance-baseline) > .002*point+1e-12):
            raise ValueError(f'Invalid simultaneous marker separation at {stamp}')
        track.append((stamp, *chassis_center(pair['A'], pair['B'], axis_deg, midpoint)))
    if len(track) < 2:
        raise ValueError('Need at least two complete simultaneous A/B observations')
    return track, bounds, len(pairs)-len(track)


def score_reference(data, replay, reference, marker_xy, match_delay_s, max_ref_gap_s, *, at_reference_times=False,
                    reference_bounds=None):
    if reference_bounds is not None:
        position_mm, clock_ms, marker_speed_mps = reference_bounds
        if not np.isfinite(reference_bounds).all() or min(reference_bounds) < 0:
            raise ValueError('Reference uncertainty bounds must be finite and nonnegative')
    uncertainty_mm = []
    required = ('odom_series','odom_host_capture','odom_host_receipt','scan_host_ready')
    if any(k not in data for k in required):
        raise ValueError('Regenerate route NPZ with full F405 capture and receipt times')
    odom, capture, receipt, ready = (np.asarray(data[k]) for k in required)
    if (capture.ndim != 1 or not len(capture) or receipt.shape != capture.shape
            or odom.shape != (len(capture), 3) or ready.ndim != 1
            or not all(np.isfinite(x).all() for x in (odom, capture, receipt, ready))):
        raise ValueError('Expected finite F405 poses, capture, receipt and scan readiness times')
    ref = np.asarray(reference,dtype=float)
    if (ref.ndim!=2 or ref.shape[1]!=3 or len(ref)<2 or not np.isfinite(ref).all()
            or np.any(np.diff(ref[:,0])<=0)):
        raise ValueError('Reference requires ordered, finite host_s,map_x_m,map_y_m')
    if (not np.isfinite([*marker_xy,match_delay_s,max_ref_gap_s]).all()
            or match_delay_s<0 or max_ref_gap_s<=0 or np.any(np.diff(capture)<=0)
            or np.any(np.diff(receipt)<0) or np.any(np.diff(ready)<0)):
        raise ValueError('Invalid timing or marker geometry')
    enable = np.asarray(data['enabled'],bool)
    anchors = np.asarray(data['odom'])[enable]
    corrected = np.asarray(replay['amcl'])[enable]
    if (np.shape(data['seed']) != (3,) or not np.isfinite(data['seed']).all()
            or not np.isfinite(anchors).all() or not np.isfinite(corrected).all()):
        raise ValueError('Expected finite map seed, scan anchors and enabled pose estimates')
    ready = ready[enable]+match_delay_s
    matched = np.flatnonzero(np.asarray(replay['supported_axes'])[enable] > 0) if 'supported_axes' in replay else []
    matched_ready = ready[matched]
    scan_ends = capture[0]+np.asarray(data['t'])[enable] if 't' in data else None
    j4_scale = None
    if 'j4_scale' in replay:
        from timber_faces import j4_scale_offset, mean_scale_retention
        j4_scale = np.asarray(replay['j4_scale'])[enable]
        if scan_ends is None or j4_scale.shape != ready.shape or not np.isfinite(j4_scale).all():
            raise ValueError('Expected one J4 scale and capture time per scan anchor')
    errors, stamps, odom_indices = [], [], []
    seed = data['seed']
    max_age = 0.
    if at_reference_times:
        queries = ref[(ref[:,0] >= receipt[0]) & (ref[:,0] <= receipt[-1]), 0]
        indices = np.searchsorted(receipt, queries, side='right') - 1
    else:
        queries, indices = receipt, range(len(receipt))
    # The online estimator discards history when an F405 capture gap exceeds 50 ms.
    # Absolute host timestamps may have less precision than the capture clock.
    gap = Localizer.odom_gap(capture[:-1], capture[1:])
    history_start = np.maximum.accumulate(np.r_[0, np.where(gap, np.arange(1,len(capture)), 0)])
    twists = data.get('odom_body_twist')
    if twists is not None and np.shape(twists) != odom.shape:
        raise ValueError('Expected one body twist per odometry frame')
    skipped = dict(future_odom=0, stale_odom=0, missing_reference=0)
    for i,now in zip(indices, queries, strict=True):
        age = now-capture[i]
        if age < 0:
            skipped['future_odom'] += 1
            continue
        if age > (Localizer.MAX_ODOM_AGE_S if at_reference_times else .05) + Localizer.CLOCK_EPS_S:
            skipped['stale_odom'] += 1
            continue
        j = np.searchsorted(ref[:,0],now,side='left')
        if j<len(ref) and abs(ref[j,0]-now)<1e-9:
            xy = ref[j,1:]
            interpolation_s = abs(ref[j,0]-now)
        elif 0<j<len(ref) and ref[j,0]-ref[j-1,0]<=max_ref_gap_s+1e-9:
            fraction=(now-ref[j-1,0])/(ref[j,0]-ref[j-1,0])
            xy=ref[j-1,1:]+fraction*(ref[j,1:]-ref[j-1,1:])
            # Bound the distance from the weighted endpoint positions to the actual
            # position at now using the speed limit over each side of the interval.
            interpolation_s = (1-fraction)*(now-ref[j-1,0]) + fraction*(ref[j,0]-now)
        else:
            skipped['missing_reference'] += 1
            continue
        # Constant velocity over the age of the most recent F405 frame.
        p=odom[i].copy()
        if at_reference_times:
            window = slice(max(history_start[i], i-4), i+1)
            twist = twists[i] if twists is not None and np.isfinite(twists[i]).all() else None
            p = predict_odom_pose(capture[window], odom[window], now, body_twist=twist,
                                  recovering=history_start[i] > 0)
        elif i and not gap[i-1]:
            p+=(odom[i]-odom[i-1])*age/(capture[i]-capture[i-1])
        elif i and twists is not None and np.isfinite(twists[i]).all():
            p = predict_odom_pose(capture[i:i+1], odom[i:i+1], now, body_twist=twists[i])
        max_age = max(max_age, age)
        k=np.searchsorted(ready,now+1e-9,side='right')-1
        if k>=0:
            yaw=corrected[k,2]-anchors[k,2]
            translation=corrected[k,:2]-rotation(yaw)@anchors[k,:2]
            if j4_scale is not None:
                retained = mean_scale_retention(max(0., now-scan_ends[k]), replay['j4_scale_lifetime_s'])
                p[:2] += j4_scale_offset(anchors[k], p, j4_scale[k]*retained)
        else:
            yaw=seed[2]
            translation=seed[:2]
        marker=rotation(yaw)@p[:2]+translation+rotation(yaw+p[2])@marker_xy
        errors.append(1000*np.linalg.norm(marker-xy))
        if reference_bounds is not None:
            uncertainty_mm.append(position_mm + marker_speed_mps*(clock_ms + 1000*interpolation_s))
        stamps.append(now)
        odom_indices.append(i)
    if not errors:
        raise ValueError('No timestamp overlap within the specified reference gap')
    idx=int(np.argmax(errors))
    def timing(index):
        now, i = stamps[index], odom_indices[index]
        last = np.searchsorted(matched_ready, now+1e-9, side='right')-1
        scan = None
        if last >= 0:
            m = matched[last]
            scan = dict(ready_host_s=float(ready[m]))
            if scan_ends is not None:
                scan.update(capture_host_s=float(scan_ends[m]), age_ms=float((now-scan_ends[m])*1000))
        return dict(host_s=float(now), error_mm=float(errors[index]),
                    odom_age_ms=float((now-capture[i])*1000),
                    odom_capture_to_receipt_ms=float((receipt[i]-capture[i])*1000),
                    odom_since_receipt_ms=float((now-receipt[i])*1000), last_timber_match=scan)

    over = np.flatnonzero(np.asarray(errors)>20)
    report = dict(peak_timing=timing(idx), first_over_20mm=timing(over[0]) if len(over) else None,
                scored=len(errors), skipped_queries=skipped, receipt_count=len(receipt),query_count=len(queries),
                max_scored_odom_age_ms=1000*max_age,peak_mm=float(errors[idx]),
                peak_host_s=float(stamps[idx]),rmse_mm=float(np.mean(np.square(errors))**.5),
                over_20mm_samples=len(over),
                max_scored_spacing_including_edges_s=float(np.diff(np.r_[receipt[0],stamps,receipt[-1]]).max()))

    if reference_bounds is not None:
        upper = np.asarray(errors) + uncertainty_mm
        lower = np.maximum(0., np.asarray(errors) - uncertainty_mm)
        status = 'within' if upper.max() <= 20 else 'exceeds' if lower.max() > 20 else 'unresolved'
        report['sampled_marker_bounds'] = dict(
            status=status, peak_lower_mm=float(lower.max()), peak_upper_mm=float(upper.max()),
            within_samples=int(np.count_nonzero(upper <= 20)), exceeds_samples=int(np.count_nonzero(lower > 20)),
            unresolved_samples=int(np.count_nonzero((lower <= 20) & (upper > 20))),
            position_bound_mm=position_mm, clock_bound_ms=clock_ms, marker_speed_bound_mps=marker_speed_mps)
    return report
