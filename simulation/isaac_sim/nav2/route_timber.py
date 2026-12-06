"""Prioritize timber members by when they constrain each axis on a recorded route."""
import numpy as np


def rank_members(model, names, replay):
    coverage = {}
    for tick, ids in enumerate(replay['face_ids']):
        for i in ids:
            member = names[i].split('/')[0]
            axis = int(np.argmax(abs(model.normal[i])))
            coverage.setdefault(member,set()).add((tick,axis))
    ranked, covered = [], set()
    while coverage:
        member = min(coverage,key=lambda k:(-len(coverage[k]-covered),k))
        if not coverage[member]-covered:
            break
        covered.update(coverage.pop(member))
        ranked.append(member)
    return ranked


def correction_timing(model, replay, data, delay_s):
    """Summarize receipt-time coverage of faces with near-axis map normals."""
    if not np.isfinite(delay_s) or delay_s < 0:
        raise ValueError('Expected nonnegative finite match delay')
    start = float(data['odom_host_capture'][0])
    end = float(data['route_end_s'])
    ready = np.asarray(data['scan_host_ready']) - start + delay_s
    if (not np.isfinite(ready).all() or np.any(np.diff(ready) < 0) or
            not np.isfinite(end) or end < 0):
        raise ValueError('Invalid scan receipt or route timing')
    groups = dict(x=[], y=[], heading=[])
    for time, faces, heading in zip(ready, replay['face_ids'], replay['heading_observed'], strict=True):
        if not 0 <= time <= end:
            continue
        for axis, key in enumerate(('x', 'y')):
            if any(abs(model.normal[f, axis]) >= .9 for f in faces):
                groups[key].append(time)
        if heading:
            groups['heading'].append(time)
    summary = {}
    for key, updates in groups.items():
        boundaries = np.array([0., *updates, end])
        gaps = np.diff(boundaries)
        i = int(np.argmax(gaps))
        summary[key] = dict(updates=len(updates), max_gap_s=float(gaps[i]),
                            gap_start_s=float(boundaries[i]), gap_end_s=float(boundaries[i+1]))
    return summary


def surrounding_axis_matches(model, names, replay, data, delay_s, host_s):
    """Bracket a scored instant by received corrections from near-axis faces."""
    result = {axis: dict(previous=None, following=None) for axis in ('x', 'y')}
    start = float(data['odom_host_capture'][0])
    for end, ready, faces in zip(data['t'], data['scan_host_ready'], replay['face_ids'], strict=True):
        ready = float(ready) + delay_s
        side = 'previous' if ready <= host_s + 1e-9 else 'following'
        for axis, key in enumerate(('x', 'y')):
            if side == 'following' and result[key][side] is not None:
                continue
            matched = list(dict.fromkeys(names[i] for i in faces if abs(model.normal[i, axis]) >= .9))
            if matched:
                result[key][side] = dict(faces=matched, capture_host_s=start + float(end),
                                         ready_host_s=ready)
    return result


def scan_input_timing(data):
    """Measure spacing and input availability from the prepared capture's clock mapping."""
    ends = np.asarray(data['t'], dtype=float)
    ready = np.asarray(data['scan_host_ready'], dtype=float) - data['odom_host_capture'][0]
    if (ends.ndim != 1 or not ends.size or ends.shape != ready.shape or
            not np.isfinite(ends).all() or not np.isfinite(ready).all() or np.any(np.diff(ends) <= 0)):
        raise ValueError('Invalid scan capture times')
    age_ms = (ready - ends) * 1000
    gaps_ms = np.diff(ends) * 1000

    def percentiles(values):
        return dict(zip(('min', 'median', 'p95', 'max'), map(float, np.percentile(values, [0, 50, 95, 100]))))

    return dict(prepared_scans=len(ends), end_to_ready_ms=percentiles(age_ms),
                end_spacing_ms=percentiles(gaps_ms) if gaps_ms.size else None,
                negative_age_count=int(np.count_nonzero(age_ms < -1e-6)))


def mirror_member(name):
    opposite = dict(North='South',South='North',West='East',East='West',
                    Bay1='Bay3',Bay2='Bay2',Bay3='Bay1')
    return '_'.join(opposite[part] for part in name.split('_'))


if __name__=='__main__':
    import argparse
    import json
    from pathlib import Path
    from tools.odom.range_calibration import RangeCalibration
    from high_speed_timing import ANGLES
    from timber_faces import TimberFaces, join_wall_segments

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scans',type=Path,help='Prepared competition route with seed, odometry and scans')
    parser.add_argument('--deskew-endpoints', action='store_true',
                        help='Use the per-return angles saved by prepare_route_capture --deskew-endpoints')
    parser.add_argument('--range-max',type=float,default=2.)
    parser.add_argument('--mirror',action='store_true',help='Return the corresponding members on the opposite side')
    parser.add_argument('--face-map',type=Path,help='Use a separate named NPZ map in the capture map frame')
    parser.add_argument('--expected-range-margin-m', type=float, default=0.,
                        help='Exclude predicted face hits this close to the effective maximum range')
    parser.add_argument('--face-range-profile',type=Path,help='Named incidence-band residual biases from stationary captures')
    parser.add_argument('--saved-survey',type=Path,help='Use measured timber geometry and verify its range correction')
    parser.add_argument('--only',nargs='+',help='Evaluate only the named candidate members')
    parser.add_argument('--max-face-incidence-deg',type=float,
                        help='Maximum angle between a ray and its predicted timber face normal')
    parser.add_argument('--pair-sparse-scans',action='store_true',
                        help='Trial: use two adjacent scans for a sparse wall-normal observation')
    parser.add_argument('--sparse-face-window-ms', type=float,
                        help='Pool unused returns on faces shorter than 1 m within this acquisition window')
    parser.add_argument('--all-sparse-residuals', action='store_true',
                        help='Trial: estimate short-face EKF median and scatter before the 25 mm inlier cut')
    parser.add_argument('--short-face-position',action='store_true',help='Use nearby short return patches for wall-normal position')
    parser.add_argument('--survey-seams', action='store_true',
                        help='Pool contiguous pieces of the same surveyed face within 0.5 degrees')
    parser.add_argument('--ekf',action='store_true',help='Fuse wall normals and yaw with planar pose covariance')
    parser.add_argument('--j4-imu-reference', type=Path,
                        help='Trial: compare wheel speed with aligned interval-mean acceleration. '
                             'NPZ requires capture_s, ready_s and level_accel_mps2[N,2] (forward, left)')
    parser.add_argument('--j4-wheel-speed', action='store_true',
                        help='Use signed wheel_speed_mps from the time-aligned steering NPZ for J4 observations')
    parser.add_argument('--j4-steering', type=Path,
                        help='Trial: measured steering NPZ with capture_s, ready_s relative to F405 capture origin, '
                             'angles_rad (forward toward left) and pivots_m (forward, left)')
    parser.add_argument('--j4-scale-model', type=float, nargs=2, metavar=('STD_FRACTION','LIFETIME_S'),
                        help='Estimate a fractional J4 correction from wall updates, with exponential decay between observations')
    parser.add_argument('--translation-gain',type=float,default=1.,help='Fraction of each observed timber XY correction to apply')
    parser.add_argument('--heading-gain',type=float,default=1.,help='Fraction of each observed timber yaw correction to apply')
    parser.add_argument('--trace',action='store_true',help='Include per-scan acquisition time and matched faces')
    parser.add_argument('--reference-csv',type=Path,help='Independent marker position on the host clock in the map frame')
    parser.add_argument('--reference-sync-csv',type=Path,
                        help='Shared events with tracker_s,host_before_s,host_after_s on the capture clock')
    parser.add_argument('--reference-rate-bound-ppm',type=float,
                        help='Bound on relative host seconds per tracker second over the run')
    parser.add_argument('--reference-bounds',type=float,nargs=3,metavar=('POSITION_MM','CLOCK_MS','MARKER_MPS'),
                        help='Independent radial position, synchronization and marker speed bounds')
    parser.add_argument('--at-reference-times',action='store_true',
                        help='Score at marker observations using causal 20 ms window XY prediction')
    markers = parser.add_mutually_exclusive_group()
    markers.add_argument('--reference-pair-xy', nargs=4, type=float, metavar=('AX','AY','BX','BY'),
                         help='Chassis-frame A/B positions in m for a CSV with simultaneous marker rows')
    parser.add_argument('--pair-setup-bounds', nargs=2, type=float, metavar=('MIDPOINT_MM','AXIS_DEG'),
                        help='Midpoint mounting/registration and marker axis alignment bounds')
    markers.add_argument('--marker-xy',nargs=2,type=float,default=(0.,0.),metavar=('X_M','Y_M'))
    parser.add_argument('--match-delay-ms',type=float,default=0.)
    parser.add_argument('--max-reference-gap-ms',type=float,default=50.)
    args = parser.parse_args()
    if args.all_sparse_residuals and not args.ekf:
        parser.error('--all-sparse-residuals requires --ekf')
    if args.sparse_face_window_ms is not None and (not np.isfinite(args.sparse_face_window_ms) or args.sparse_face_window_ms <= 0):
        parser.error('--sparse-face-window-ms requires a positive finite duration')
    if args.j4_scale_model and (not args.ekf or not np.isfinite(args.j4_scale_model).all() or min(args.j4_scale_model) <= 0):
        parser.error('--j4-scale-model requires --ekf and positive finite parameters')
    if args.ekf and (args.heading_gain != 1. or args.translation_gain != 1.):
        parser.error('Fixed gains cannot be combined with --ekf')
    if (args.reference_sync_csv is None) != (args.reference_rate_bound_ppm is None):
        parser.error('Reference clock mapping requires both sync events and a rate bound')
    if args.reference_sync_csv and not args.reference_csv:
        parser.error('--reference-sync-csv requires --reference-csv')
    if args.reference_pair_xy is not None and not args.reference_csv:
        parser.error('--reference-pair-xy requires --reference-csv')
    if args.pair_setup_bounds is not None and args.reference_pair_xy is None:
        parser.error('--pair-setup-bounds requires --reference-pair-xy')
    if args.reference_bounds is not None and not args.reference_csv:
        parser.error('--reference-bounds requires --reference-csv')
    if args.at_reference_times and not args.reference_csv:
        parser.error('--at-reference-times requires --reference-csv')
    if not np.isfinite(args.range_max) or args.range_max<=.1:
        parser.error('Expected finite effective range above 0.1 m')
    with np.load(args.scans) as f:
        d = dict(f)
    bearings = None
    if args.deskew_endpoints:
        if not {'beam_bearings','endpoint_ranges'} <= d.keys():
            parser.error('Capture lacks individual endpoints. Prepare it with --deskew-endpoints')
        if d['endpoint_ranges'].shape != d['ranges'].shape:
            parser.error('Endpoint ranges must match the prepared scan dimensions')
        d['ranges'] = d['endpoint_ranges']
        bearings = d['beam_bearings']
    max_expected = None
    if not np.isfinite(args.expected_range_margin_m) or args.expected_range_margin_m < 0:
        parser.error('Expected a nonnegative finite range margin')
    if args.expected_range_margin_m:
        recorded_max = np.asarray(d.get('scan_range_max_m', d.get('range_max', args.range_max)))
        if recorded_max.ndim and recorded_max.shape != np.shape(d['t']):
            parser.error('Expected one recorded range limit per scan')
        max_expected = np.broadcast_to(np.minimum(args.range_max, recorded_max), np.shape(d['t'])) - args.expected_range_margin_m
        if not np.isfinite(max_expected).all() or np.any(max_expected <= .1):
            parser.error('Expected range margin must leave usable range above 0.1 m')
    if args.face_map:
        with np.load(args.face_map) as mapped:
            if not {'edges','face_names'} <= set(mapped.files):
                parser.error('--face-map requires edges and face_names')
            if RangeCalibration.from_metadata(mapped) != RangeCalibration.from_metadata(d):
                parser.error('Range correction differs between capture and named map')
            names = mapped['face_names'].tolist()
            edges = mapped['edges']
    elif 'face_names' in d:
        if 'edges' not in d:
            parser.error('Named map requires edges')
        names = d['face_names'].tolist()
        edges = d['edges']
    else:
        from competition_speed_replay import cross_section
        names = []
        edges,_ = cross_section(.0398,names)
    d['ranges'] = np.where((d['ranges']>=.1)&(d['ranges']<=args.range_max),d['ranges'],np.inf)
    if args.saved_survey:
        from competition_speed_replay import move_bay
        survey = json.loads(args.saved_survey.read_text())['survey']
        if RangeCalibration.from_metadata(survey) != RangeCalibration.from_metadata(d):
            parser.error('Range correction differs between capture and survey')
        offsets = survey['members'] if 'members' in survey else {survey['bay']:survey['offset']}
        for group,offset in offsets.items():
            edges = move_bay(edges,names,group,offset)
    edges, names = join_wall_segments(edges, names)
    model = TimberFaces(edges,d.get('angles',ANGLES),short_face_position=args.short_face_position,
                        max_incidence_deg=args.max_face_incidence_deg)
    if args.face_range_profile:
        profile = json.loads(args.face_range_profile.read_text())
        if RangeCalibration.from_profile_metadata(profile['base_calibration']) != RangeCalibration.from_metadata(d):
            parser.error('Base range correction differs between face profile and capture')
        model.use_face_range_profile(names, profile['incidence_band_deg'], profile['radial_bias_m_by_face'])
    if args.only:
        members = [n.split('/')[0] for n in names]
        if set(args.only)-set(members):
            parser.error('Unknown timber candidate')
        model.candidate &= np.isin(members,args.only)
    if args.survey_seams:
        model.use_survey_seams(names)
    imu_samples = None
    inertial_ends = []
    if args.j4_imu_reference:
        if not args.j4_wheel_speed:
            parser.error('--j4-imu-reference requires --j4-wheel-speed')
        with np.load(args.j4_imu_reference) as imu:
            fields = ('capture_s','level_accel_mps2','ready_s')
            if not set(fields) <= set(imu.files):
                parser.error('IMU NPZ needs capture_s, level_accel_mps2 and ready_s')
            imu_samples = tuple(imu[key] for key in fields)
    if args.j4_wheel_speed and not args.j4_steering:
        parser.error('--j4-wheel-speed requires --j4-steering')
    steering = None
    if args.j4_steering:
        if not args.j4_scale_model or not {'odom_series','odom_host_capture','odom_host_receipt'} <= d.keys():
            parser.error('--j4-steering needs --j4-scale-model and timestamped F405 odometry')
        from tools.odom.steering_scale import steering_scale_observations
        with np.load(args.j4_steering) as measured:
            if not {'capture_s','ready_s','angles_rad','pivots_m'} <= set(measured.files):
                parser.error('Steering NPZ needs capture_s, ready_s, angles_rad and pivots_m')
            if args.j4_wheel_speed and 'wheel_speed_mps' not in measured:
                parser.error('--j4-wheel-speed needs wheel_speed_mps in the steering NPZ')
            epoch = d['odom_host_capture'][0]
            steering = steering_scale_observations(d['odom_host_capture']-epoch, d['odom_series'],
                d['odom_host_receipt']-epoch, measured['capture_s'], measured['angles_rad'],
                measured['ready_s'], measured['pivots_m'],
                wheel_speed_mps=measured['wheel_speed_mps'] if args.j4_wheel_speed else None,
                imu_samples=imu_samples, inertial_window_ends=inertial_ends)
    replay = model.replay(d,heading_gain=args.heading_gain,translation_gain=args.translation_gain,ekf=args.ekf,
                          pair_sparse_scans=args.pair_sparse_scans,trace_updates=args.trace and args.ekf,
                          max_expected_ranges=max_expected, j4_scale_model=args.j4_scale_model,
                          use_all_sparse_residuals=args.all_sparse_residuals, beam_bearings=bearings, steering_observations=steering,
                          sparse_face_window_s=None if args.sparse_face_window_ms is None else args.sparse_face_window_ms*.001)
    order = rank_members(model,names,replay)
    if args.mirror:
        order = list(map(mirror_member,order))
    observed = np.asarray(replay['heading_observed'],dtype=bool)
    times = np.asarray(d['t'])
    gap = np.diff(np.r_[0.,times[observed],float(d.get('route_end_s',times[-1]))]).max()
    report = dict(members=order,range_max_m=args.range_max,mirrored=args.mirror,scans=len(times),
                  heading_scans=int(observed.sum()),max_heading_gap_s=float(gap))
    if args.j4_scale_model:
        report['j4_scale_model'] = dict(std_fraction=args.j4_scale_model[0], lifetime_s=args.j4_scale_model[1],
                                        peak_abs_fraction=max(map(abs,replay['j4_scale'])))
    if max_expected is not None:
        report.update(expected_range_margin_m=args.expected_range_margin_m,
                      min_expected_limit_m=float(min(max_expected)), max_expected_limit_m=float(max(max_expected)))
    if args.survey_seams:
        report['survey_seams'] = True
    if args.ekf:
        report['estimator'] = 'ekf'
    else:
        report.update(heading_gain=args.heading_gain, translation_gain=args.translation_gain)
    if args.max_face_incidence_deg is not None:
        report['max_face_incidence_deg'] = args.max_face_incidence_deg
    if args.face_range_profile:
        report['face_range_profile'] = dict(incidence_band_deg=profile['incidence_band_deg'],
                                            radial_bias_m_by_face=profile['radial_bias_m_by_face'])
    if args.sparse_face_window_ms is not None:
        report['sparse_face_window_ms'] = args.sparse_face_window_ms
    if steering is not None:
        report['steering_scale'] = dict(qualified_windows=len(steering), std_fraction=.015, common_zero_prior_deg=2.)
    if args.j4_wheel_speed:
        report['steering_scale']['common_speed_prior_fraction'] = .02
    if args.j4_imu_reference:
        report['steering_scale']['inertial_substitutions'] = len(inertial_ends)
    if args.deskew_endpoints:
        report['deskew_endpoints'] = True
    if args.all_sparse_residuals:
        report['all_sparse_residuals'] = True
    if args.pair_sparse_scans or args.sparse_face_window_ms is not None or args.all_sparse_residuals:
        report['pair_sparse_scans'] = True
    if args.short_face_position:
        report['short_face_position'] = True
    if 'scan_host_ready' in d and 'odom_host_capture' in d and 'route_end_s' in d:
        report['scan_input_timing'] = scan_input_timing(d)
        report['timber_update_timing'] = correction_timing(model, replay, d, args.match_delay_ms*.001)
    if args.reference_csv:
        import csv
        from score_reference import paired_center_track, score_reference
        bounds = args.reference_bounds
        with args.reference_csv.open(newline='') as stream:
            rows = csv.DictReader(stream)
            if args.reference_sync_csv:
                from tools.odom.reference_clock import map_reference_clock
                try:
                    with args.reference_sync_csv.open(newline='') as events:
                        rows, clock_report = map_reference_clock(rows, csv.DictReader(events),
                                                                args.reference_rate_bound_ppm)
                except (ValueError, KeyError) as exc:
                    parser.error(str(exc))
                if bounds is not None:
                    point, extra_clock_ms, speed = bounds
                    bounds = (point, extra_clock_ms + clock_report['max_conversion_bound_ms'], speed)
            if args.reference_pair_xy is None:
                ref=[[float(row[k]) for k in ('host_s','map_x_m','map_y_m')] for row in rows]
            else:
                try:
                    ref, bounds, incomplete = paired_center_track(rows, args.reference_pair_xy,
                                                                  bounds, args.pair_setup_bounds)
                except (ValueError, KeyError) as exc:
                    parser.error(str(exc))
        report['reference'] = score_reference(d,replay,ref,args.marker_xy,args.match_delay_ms*.001,
                                              args.max_reference_gap_ms*.001, at_reference_times=args.at_reference_times,
                                              reference_bounds=bounds)
        if args.reference_sync_csv:
            report['reference']['clock_mapping'] = clock_report
        if args.reference_pair_xy is not None:
            scored = report['reference']
            scored.update(target='chassis_center', complete_pairs=len(ref), incomplete_pair_times=incomplete)
            if bounds is not None:
                center_bounds = scored.pop('sampled_marker_bounds')
                center_bounds['center_speed_bound_mps'] = center_bounds.pop('marker_speed_bound_mps')
                scored['sampled_center_bounds'] = center_bounds
    if args.trace and args.reference_csv:
        for event in ('peak_timing', 'first_over_20mm'):
            timing = report['reference'][event]
            if timing is not None:
                timing['axis_matches'] = surrounding_axis_matches(
                    model, names, replay, d, args.match_delay_ms*.001, timing['host_s'])
    if args.trace:
        report['trace'] = [dict(t_s=float(t),faces=list(dict.fromkeys(names[i] for i in ids)),heading=bool(h))
                           for t,ids,h in zip(times,replay['face_ids'],observed,strict=True)]
        if args.j4_scale_model:
            for scan, scale, std in zip(report['trace'], replay['j4_scale'], replay['j4_scale_std'], strict=True):
                scan.update(j4_scale_fraction=scale, j4_scale_std_fraction=std)
        if steering is not None:
            for scan, bias in zip(report['trace'], replay['steering_zero_error_rad'], strict=True):
                scan['steering_zero_error_rad'] = bias
        if args.j4_wheel_speed:
            for scan, bias in zip(report['trace'], replay['drive_speed_error_fraction'], strict=True):
                scan['drive_speed_error_fraction'] = bias
        if args.ekf:
            for scan, updates in zip(report['trace'], replay['updates'], strict=True):
                scan['updates'] = []
                for u in updates:
                    item = dict(kind=u['kind'], faces=list(dict.fromkeys(names[i] for i in u['face_ids'])),
                                innovation=u['innovation'], sigma=u['sigma'], delta_map=u['delta_map'])
                    if u['kind'] == 'steering_scale':
                        item.update(window_end_s=u['window_end_s'], ready_s=u['ready_s'])
                        if args.j4_imu_reference:
                            item['inertial_substitution'] = u['window_end_s'] in inertial_ends
                    if 'matched_beams' in u:
                        item.update(matched_beams=u['matched_beams'], inlier_beams=u['inlier_beams'])
                    if 'capture_count' in u:
                        item.update(capture_count=u['capture_count'], span_s=u['span_s'])
                    if args.j4_scale_model:
                        item['delta_j4_scale'] = u['delta_j4_scale']
                    scan['updates'].append(item)
    print(json.dumps(report,allow_nan=False))
