"""Match scans to visible, preselected planar timber faces on a known map."""
import numpy as np

from calibrate_lidar import relative, rotation
from high_speed_timing import ANGLES


def segment_joints(pieces):
    joints = {}
    for i, piece in enumerate(pieces):
        for end, point in enumerate(piece):
            joints.setdefault(tuple(point), []).append((i, end))
    # Two segment ends can also meet the interior of an unsplit crossing member.
    delta = pieces[:, 1] - pieces[:, 0]
    length = np.linalg.norm(delta, axis=1)
    tangent = delta / length[:, None]
    for point, incident in joints.items():
        if len(incident) != 2:
            continue
        offset = point - pieces[:, 0]
        along = np.sum(offset*tangent, axis=1)
        across = offset[:, 0]*tangent[:, 1] - offset[:, 1]*tangent[:, 0]
        crossing = (along > 1e-9) & (along < length-1e-9) & (abs(across) <= 1e-9)
        incident.extend((int(j), None) for j in np.flatnonzero(crossing))
    return joints


def join_wall_segments(edges, face_names):
    """Join contiguous collinear pieces of the same explicitly identified physical face."""
    edges = np.asarray(edges, dtype=float)
    if np.ndim(face_names) != 1:
        raise ValueError('Expected one physical face name per segment')
    names = list(face_names)
    if (edges.ndim != 2 or edges.shape[1] != 4 or len(edges) != len(names) or not len(edges)
            or not np.isfinite(edges).all() or any(not isinstance(n, str) or not n for n in names)):
        raise ValueError('Expected a finite segment and a physical face name for each map entry')
    pieces = edges.reshape(-1, 2, 2)
    if np.any(np.all(pieces[:, 0] == pieces[:, 1], axis=1)):
        raise ValueError('Wall segments must have positive length')
    neighbors = segment_joints(pieces)

    used = set()
    joined, labels = [], []
    for i, (a, b) in enumerate(pieces):
        if i in used:
            continue
        used.add(i)
        direction = (b-a) / np.linalg.norm(b-a)
        normal = np.array([-direction[1], direction[0]])

        def extend(point, sign):
            while True:
                incident = neighbors[tuple(point)]
                remaining = [(j, end) for j, end in incident if j not in used]
                if len(incident) != 2 or len(remaining) != 1:
                    return point
                j, end = remaining[0]
                if names[j] != names[i]:
                    return point
                other = pieces[j, 1-end]
                # Use the original line throughout, to avoid accumulating small turns.
                if abs((other-a) @ normal) > 1e-9 or sign * ((other-point) @ direction) <= 0:
                    return point
                used.add(j)
                point = other

        joined.append(np.concatenate((extend(a, -1), extend(b, 1))))
        labels.append(names[i])
    return np.array(joined), labels


def j4_scale_offset(start, end, scale):
    """Additional XY travel for a fractional J4 error, in the input poses' frame."""
    start, end = np.asarray(start), np.asarray(end)
    yaw_delta = (end[..., 2]-start[..., 2]+np.pi) % (2*np.pi)-np.pi
    mid = start[..., 2]+.5*yaw_delta
    left = np.stack((-np.sin(mid), np.cos(mid)), axis=-1)
    distance = np.sum(left*(end[..., :2]-start[..., :2]), axis=-1) + .200*yaw_delta
    return left*(distance*scale)[..., None]


def mean_scale_retention(elapsed, lifetime_s):
    """Mean of a scale decaying exponentially over a movement interval."""
    x = np.asarray(elapsed, dtype=float) / lifetime_s
    return np.divide(-np.expm1(-x), x, out=np.ones_like(x), where=x>0)


def update_wall_estimate(pose, covariance, observations, contributions=None):
    """Linearized wall-normal and heading update, with Joseph covariance propagation."""
    jacobians, residuals, variances = zip(*observations)
    design = np.asarray(jacobians)
    noise = np.diag(variances)
    innovation_cov = design @ covariance @ design.T + noise
    gain = np.linalg.solve(innovation_cov, design @ covariance).T
    if contributions is not None:
        contributions.extend((gain * np.asarray(residuals)).T)
    posterior = pose + gain @ residuals
    remaining = np.eye(len(pose)) - gain @ design
    return posterior, remaining @ covariance @ remaining.T + gain @ noise @ gain.T


class _SparseScanHistory:
    """Unconsumed, time-stamped endpoints from the same physical segment."""

    def __init__(self, odom, previous, stamp, previous_stamp, lengths, window_s, scale, use_all_sparse_residuals):
        self.odom = odom
        self.stamp = stamp
        self.lengths = lengths
        self.window_s = window_s
        self.scale = scale
        self.pending = {}
        self.paired_faces = set()
        self.spans = {}
        self.use_all_sparse_residuals = use_all_sparse_residuals
        self.before_clipping = {}
        for face, frames in previous.items():
            if self.extended(face):
                keep = [frame for frame in frames if stamp-frame[0] <= window_s+1e-9]
            else:
                keep = [frame for frame in frames if frame[0] == previous_stamp]
            if keep:
                self.pending[face] = keep

    def extended(self, face):
        return self.window_s is not None and self.lengths[face] < 1.

    def normal_observation(self, face, pose, arms, start, normal, tangent):
        minimum = 2 if self.extended(face) else 3
        if len(arms) < minimum:
            return None
        body_to_odom = rotation(self.odom[2]).T
        map_to_body = rotation(pose[2])
        endpoints = self.odom[:2] + (arms @ map_to_body) @ body_to_odom
        frames = self.pending.setdefault(face, [])
        frames.append((self.stamp, self.odom, endpoints))
        if len(frames) < 2 or sum(len(points) for _, _, points in frames) < 12:
            return None
        registered = []
        for _, old_odom, points in frames[:-1]:
            displacement = points - self.odom[:2]
            if self.extended(face) and self.scale:
                displacement -= j4_scale_offset(old_odom, self.odom, self.scale)
            registered.append((displacement @ body_to_odom.T) @ map_to_body.T)
        registered.append(arms)
        combined = np.vstack(registered)
        residuals = (start - pose[:2] - combined) @ normal
        good = abs(residuals - np.median(residuals)) <= .025
        frame_index = np.repeat(np.arange(len(frames)), [len(frame) for frame in registered])
        counts = np.bincount(frame_index[good], minlength=len(frames))
        if (good.sum() < 12 or counts[-1] < minimum or np.count_nonzero(counts >= minimum) < 2
                or np.ptp(combined[good] @ tangent) < .06):
            return None
        if self.use_all_sparse_residuals and self.lengths[face] < 1.:
            levers = combined[:,0]*normal[1] - combined[:,1]*normal[0]
            self.before_clipping[face] = residuals, levers, int(good.sum())
        self.paired_faces.add(face)
        if self.extended(face):
            self.spans[face] = (len(frames), self.stamp-frames[0][0])
        del self.pending[face]
        arms = combined[good]
        levers = arms[:,0]*normal[1] - arms[:,1]*normal[0]
        return 0., normal, residuals[good], levers, [face]


class TimberFaces:
    def __init__(self, edges, angles=ANGLES, *, short_face_position=False, max_incidence_deg=None):
        self.min_normal_projection = .15
        if max_incidence_deg is not None:
            if not np.isfinite(max_incidence_deg) or not 0 < max_incidence_deg <= 90:
                raise ValueError('Maximum face incidence must be in (0, 90] degrees')
            self.min_normal_projection = max(.15, np.cos(np.deg2rad(max_incidence_deg)))
        self.short_face_position = short_face_position
        self.angles = np.asarray(angles,dtype=float)
        if self.angles.ndim != 1 or not self.angles.size or not np.isfinite(self.angles).all():
            raise ValueError("Expected finite scan bearings")
        edges = np.asarray(edges)
        self.edges = edges
        self.seam_names = None
        self.face_range_bias = None
        self.start = edges[:, :2]
        delta = edges[:, 2:] - self.start
        self.length = np.linalg.norm(delta, axis=1)
        self.tangent = delta / self.length[:, None]
        self.normal = self.tangent[:, ::-1].copy()
        self.normal[:, 0] *= -1
        # Short end caps can occlude a ray but give unreliable orientation.
        self.candidate = self.length >= .4

    def use_face_range_profile(self, names, band_deg, biases):
        low, high = band_deg
        if not 0 < low < high < 90 or len(names) != len(self.edges):
            raise ValueError('Invalid incidence band or map face count')
        if not biases or set(biases)-set(names) or not np.isfinite(list(biases.values())).all():
            raise ValueError('Expected finite range biases keyed by known map faces')
        self.face_range_bias = np.array([biases.get(name,0.) for name in names])
        self.face_range_cos = np.cos(np.deg2rad([high,low]))

    def use_survey_seams(self, names):
        """Pool nearby normals only along connected, selected pieces of a surveyed face."""
        if len(names) != len(self.edges) or any(not isinstance(n, str) or not n for n in names):
            raise ValueError('Expected one physical face name per edge')
        self.seam_names = tuple(names)
        self._build_seams()

    def _build_seams(self):
        self.seam_candidates = self.candidate.copy()
        pieces = self.edges.reshape(-1, 2, 2)
        joints = segment_joints(pieces)
        self.group = np.arange(len(pieces))
        self.margin = np.full((len(pieces), 2), .025)
        visited = set()
        limit = np.cos(np.deg2rad(.5))
        for root in np.flatnonzero(self.candidate):
            if root in visited:
                continue
            visited.add(root)
            pending = [root]
            while pending:
                i = pending.pop()
                for end, point in enumerate(pieces[i]):
                    incident = joints[tuple(point)]
                    if len(incident) != 2:
                        continue
                    j, other_end = incident[1] if incident[0] == (i, end) else incident[0]
                    if (j in visited or not self.candidate[j] or
                            self.seam_names[j] != self.seam_names[root]):
                        continue
                    # Away from a shared endpoint, the pieces must run in opposite directions.
                    alignment = self.tangent[i] @ self.tangent[j]
                    if ((1 if end == other_end else -1)*alignment > -limit or
                            abs(self.tangent[root] @ self.tangent[j]) < limit):
                        continue
                    self.margin[i, end] = self.margin[j, other_end] = 0.
                    self.group[j] = root
                    visited.add(j)
                    pending.append(j)

    def match(self, pose, mount, ranges, selected_ids=None, *, min_heading_info=3., observations=None, scan_pair=None, observation_sources=None, max_expected_range_m=None, beam_bearings=None):
        mount_xy = mount[:2] @ rotation(pose[2]).T
        origin = pose[:2] + mount_xy
        if np.shape(ranges) != self.angles.shape:
            raise ValueError("Range count differs from bearing count")
        bearings = self.angles if beam_bearings is None else beam_bearings
        azimuth = bearings + pose[2] + mount[2]
        rays = np.column_stack((np.cos(azimuth), np.sin(azimuth)))
        rate = rays @ self.normal.T
        with np.errstate(divide='ignore', invalid='ignore'):
            distance = np.sum((self.start-origin)*self.normal,axis=1) / rate
            origin_offset = origin-self.start
            fraction = np.sum(origin_offset*self.tangent,axis=1) + distance*(rays @ self.tangent.T)
        hits = (distance > 0) & (fraction >= 0) & (fraction <= self.length)
        distances = np.where(hits, distance, np.inf)
        face = np.argmin(distances,axis=1)
        idx = np.arange(len(rays))
        expected = distances[idx,face]
        if self.face_range_bias is not None:
            incidence = abs(rate[idx,face])
            lower, upper = self.face_range_cos
            in_band = np.isfinite(expected) & (incidence > lower) & (incidence <= upper)
            ranges = ranges - np.where(in_band, self.face_range_bias[face], 0.)
        along = fraction[idx,face]
        if self.seam_names is None:
            group = face
            lower = upper = .025
        else:
            if not np.array_equal(self.candidate, self.seam_candidates):
                self._build_seams()
            group = self.group[face]
            lower, upper = self.margin[face].T
        valid = (np.isfinite(ranges) & np.isfinite(expected) & self.candidate[face] &
                 (along > lower) & (along < self.length[face]-upper) &
                 (abs(rate[idx,face]) > self.min_normal_projection))
        # Near the sensor cutoff, preferential loss of long returns biases the observed median.
        if max_expected_range_m is not None:
            valid &= expected <= max_expected_range_m
        idx = np.flatnonzero(valid)
        idx = idx[abs(ranges[idx]-expected[idx]) < .07]
        # Fit yaw on each plane after removing its mean residual. Translation
        # cancels in this fit, including when only one orientation is visible.
        groups = []
        for f in np.unique(group[idx]):
            ids = idx[group[idx] == f]
            if len(ids) < 12 and scan_pair is None:
                continue
            arm = mount_xy + ranges[ids,None]*rays[ids]
            n = self.normal[f]
            pieces = face[ids]
            if self.seam_names is not None and np.any(pieces != f):
                # Each beam keeps its true plane. Express its residual and yaw
                # derivative in units of displacement along the common normal.
                local = self.normal[pieces]
                projection = local @ n
                error = np.sum((self.start[pieces]-pose[:2]-arm)*local, axis=1)/projection
                lever = (arm[:,0]*local[:,1]-arm[:,1]*local[:,0])/projection
                coordinate = arm @ self.tangent[f]
            else:
                error = (self.start[f]-pose[:2]-arm) @ n
                lever = arm[:,0]*n[1]-arm[:,1]*n[0]
                coordinate = along[ids]
            if len(ids) < 12 or (not self.short_face_position and np.ptp(coordinate) < .25):
                if scan_pair is not None and np.all(pieces == f):
                    paired = scan_pair.normal_observation(f, pose, arm, self.start[f], n, self.tangent[f])
                    if paired is not None:
                        groups.append(paired)
                continue
            med = np.median(error)
            good = abs(error-med) <= .025
            if good.sum() < 12:
                continue
            lever, error = lever[good], error[good]
            spread = lever-lever.mean()
            info = float(spread @ spread)
            if self.short_face_position:
                span = np.ptp(coordinate[good])
                if span < .25:
                    if span < .06 or np.median(ranges[ids][good]) > .75:
                        continue
                    # A narrow patch supplies normal distance but no independent wall yaw.
                    info = 0.
            if scan_pair is not None:
                scan_pair.pending.pop(f, None)
            groups.append((info, n, error, lever, np.unique(pieces[good])))
        if not groups:
            return pose, 0, False
        # Rank by the angular information carried by measured, unoccluded rays.
        # Retain one face per independent normal direction.
        selected = []
        for group in sorted(groups,key=lambda g:(-g[0], -len(g[2]) if self.short_face_position else 0)):
            if all(abs(group[1] @ g[1]) < .9 for g in selected):
                selected.append(group)
        info = sum(g[0] for g in selected)
        has_heading = info >= min_heading_info
        yaw = sum((lever-lever.mean()) @ (err-err.mean()) for score,_,err,lever,_ in selected if score>0)/info if has_heading else 0.
        if abs(yaw) > np.deg2rad(1.):
            return pose, 0, False
        offset = sum(n*np.median(err-lever*yaw) for _,n,err,lever,_ in selected)
        if np.linalg.norm(offset) > .05:
            return pose, 0, False
        if observations is not None:
            for _, normal, residuals, levers, faces in selected:
                if scan_pair is not None and len(faces) == 1 and faces[0] in scan_pair.before_clipping:
                    residuals, levers, _ = scan_pair.before_clipping[faces[0]]
                centered = residuals - levers*yaw
                center = np.median(centered)
                sigma = 1.4826*np.median(abs(centered-center))
                # Standard error of a median plus a floor for correlated beam errors.
                variance = .0025**2 + (1.253*sigma)**2 / len(centered)
                if scan_pair is not None:
                    # Relative-motion uncertainty grows between the oldest and newest return.
                    variance += sum((.030*scan_pair.spans[f][1])**2 for f in faces if f in scan_pair.spans)
                lever = np.median(levers)
                if observation_sources is not None:
                    paired = scan_pair is not None and any(f in scan_pair.paired_faces for f in faces)
                    observation_sources.append(('paired_normal' if paired else 'normal', list(map(int,faces))))
                observations.append(([*normal,lever], center+lever*yaw, variance))
            if has_heading:
                if observation_sources is not None:
                    faces = [int(f) for info, _, _, _, ids in selected if info > 0 for f in ids]
                    observation_sources.append(('heading', faces))
                observations.append(([0.,0.,1.], yaw, max(np.deg2rad(.12)**2, .018**2/info)))
        if selected_ids is not None:
            selected_ids.extend(int(i) for g in selected for i in g[-1])
        return pose+np.r_[offset,yaw],len(selected),has_heading

    def replay(self, data, *, heading_gain=1., translation_gain=1., ekf=False, pair_sparse_scans=False, trace_updates=False, max_expected_ranges=None, j4_scale_model=None, sparse_face_window_s=None, use_all_sparse_residuals=False, beam_bearings=None,
               steering_observations=None, steering_std=.015):
        if not 0 <= heading_gain <= 1:
            raise ValueError('Heading gain must be between zero and one')
        if not 0 <= translation_gain <= 1:
            raise ValueError('Translation gain must be between zero and one')
        if ekf and (heading_gain != 1. or translation_gain != 1.):
            raise ValueError('Fixed gains cannot be combined with the EKF')
        if use_all_sparse_residuals:
            if not ekf:
                raise ValueError('Sparse residual statistics require the EKF')
            pair_sparse_scans = True
        if ekf:
            covariance = np.diag([.008**2, .008**2, np.deg2rad(.20)**2])
            noise_per_m = np.diag([.002**2, .002**2, np.deg2rad(.035)**2])
        scale = 0.
        scales, scale_std = [], []
        if j4_scale_model is not None:
            if (not ekf or np.shape(j4_scale_model) != (2,) or not np.isfinite(j4_scale_model).all()
                    or np.any(np.asarray(j4_scale_model) <= 0)):
                raise ValueError('J4 scale estimation requires an EKF, positive scale deviation and lifetime')
            scale_sigma, lifetime_s = j4_scale_model
            covariance = np.diag([*covariance.diagonal(), scale_sigma**2])
        pose = data['seed'].copy()
        steering_cursor = 0
        drive_calibration = np.empty(0)
        bias_history = []
        speed_bias_history = []
        if steering_observations is not None:
            steering_observations = np.asarray(steering_observations, dtype=float)
            if (j4_scale_model is None or steering_observations.ndim != 2 or steering_observations.shape[1] not in (4, 5)
                    or not np.isfinite(steering_observations).all() or not np.isfinite(steering_std) or steering_std <= 0):
                raise ValueError('Steering observations require the J4 scale model, finite rows and positive deviation')
            # Optional common drive speed error joins the common steering zero error.
            calibration_std = [np.deg2rad(2.), .02][:steering_observations.shape[1]-3]
            drive_calibration = np.zeros(len(calibration_std))
            covariance = np.diag([*covariance.diagonal(), *np.square(calibration_std)])
            ends, ready = steering_observations[:, :2].T
            if np.any(np.diff(ends) <= 0) or np.any(ready < ends-1e-9):
                raise ValueError('Invalid steering observation capture or availability time')
        wall_latent_columns = [0.] * (1+len(drive_calibration))
        previous = np.zeros(3)
        poses, ranks, observed = [], [], []
        associations = []
        update_trace = []
        pending = {}
        previous_time = None
        if sparse_face_window_s is not None:
            if not np.isfinite(sparse_face_window_s) or sparse_face_window_s <= 0:
                raise ValueError('Sparse face history requires a positive finite window')
            pair_sparse_scans = True
        if pair_sparse_scans or j4_scale_model is not None:
            times = np.asarray(data['t'])
            if not np.isfinite(times).all() or np.any(np.diff(times) <= 0):
                raise ValueError('Expected increasing finite scan capture times')
        if max_expected_ranges is None:
            max_expected_ranges = [None] * len(data['t'])
        else:
            limits = np.asarray(max_expected_ranges)
            if limits.shape != np.shape(data['t']) or not np.isfinite(limits).all() or np.any(limits <= 0):
                raise ValueError("Expected one positive finite predicted range limit per scan")
        bearings = beam_bearings
        if bearings is None:
            bearings = [None]*len(data['t'])
        else:
            bearings = np.asarray(bearings, dtype=float)
            if bearings.shape != (len(data['t']), len(self.angles)) or not np.isfinite(bearings).all():
                raise ValueError('Expected a finite deskewed bearing for each scan bin')
        for scan_bearings,stamp,odom,ranges,enabled,limit in zip(bearings,data['t'],data['odom'],data['ranges'],data['enabled'],
                                                  max_expected_ranges,strict=True):
            delta = relative(previous,odom)
            travel = rotation(pose[2]) @ delta[:2]
            if ekf:
                transition = np.eye(len(covariance))
                if j4_scale_model is not None:
                    elapsed = 0. if previous_time is None else stamp-previous_time
                    retention = np.exp(-elapsed/lifetime_s)
                    map_rotation = rotation(pose[2]-previous[2])
                    transition[:2, 3] = map_rotation @ j4_scale_offset(previous, odom, mean_scale_retention(elapsed, lifetime_s))
                    travel += transition[:2, 3]*scale
                    transition[3, 3] = retention
                    scale *= retention
                transition[:2, 2] = [-travel[1], travel[0]]
                covariance = transition @ covariance @ transition.T
                covariance[:3, :3] += np.linalg.norm(travel)*noise_per_m
                if j4_scale_model is not None:
                    covariance[3, 3] += (1.-retention**2)*scale_sigma**2
            pose[:2] += travel
            pose[2] += delta[2]
            rank, heading = 0, False
            used = []
            pair = None
            if pair_sparse_scans and enabled:
                adjacent = previous_time is not None and stamp - previous_time <= .050000001
                pair = _SparseScanHistory(odom, pending if adjacent else {}, stamp, previous_time,
                                          self.length, sparse_face_window_s, scale, use_all_sparse_residuals)
            previous_time = stamp
            pending = pair.pending if pair is not None else {}
            updates = []
            if enabled:
                predicted = pose
                observations = [] if ekf else None
                sources = [] if trace_updates and ekf else None
                pose,rank,heading = self.match(predicted,data['laser'],ranges,used,observations=observations,
                                               scan_pair=pair,observation_sources=sources,max_expected_range_m=limit,
                                               beam_bearings=scan_bearings)
                if observations:
                    contributions = [] if trace_updates else None
                    if j4_scale_model is not None:
                        # A wall observes pose. The scale update comes from its covariance with pose.
                        observations = [([*row, *wall_latent_columns], error, variance)
                                        for row, error, variance in observations]
                        state, covariance = update_wall_estimate(np.r_[predicted, scale, drive_calibration], covariance, observations, contributions)
                        pose, scale, drive_calibration = state[:3], state[3], state[4:]
                    else:
                        pose, covariance = update_wall_estimate(predicted,covariance,observations,contributions)
                    if trace_updates:
                        for (kind, faces), (_, residual, variance), delta in zip(
                                sources, observations, contributions, strict=True):
                            update = dict(kind=kind, face_ids=faces, innovation=float(residual),
                                          sigma=float(np.sqrt(variance)), delta_map=delta[:3].tolist())
                            if kind == 'paired_normal' and pair is not None and faces[0] in pair.spans:
                                update['capture_count'], update['span_s'] = pair.spans[faces[0]]
                            if kind == 'paired_normal' and pair is not None and faces[0] in pair.before_clipping:
                                residuals, _, inliers = pair.before_clipping[faces[0]]
                                update.update(matched_beams=len(residuals), inlier_beams=inliers)
                            if j4_scale_model is not None:
                                update['delta_j4_scale'] = float(delta[3])
                            updates.append(update)
                if rank and translation_gain != 1.:
                    pose[:2] = predicted[:2] + translation_gain*(pose[:2]-predicted[:2])
                if heading and heading_gain != 1.:
                    pose[2] = predicted[2] + heading_gain*(pose[2]-predicted[2])
            while steering_observations is not None and steering_cursor < len(steering_observations):
                observation = steering_observations[steering_cursor]
                end, ready, measured_scale = observation[:3]
                sensitivity = observation[3:]
                if ready > stamp+1e-9:
                    break
                steering_cursor += 1
                if stamp-end > .100+1e-9:
                    continue
                residual = measured_scale-scale-sensitivity @ drive_calibration
                state = np.r_[pose, scale, drive_calibration]
                posterior, covariance = update_wall_estimate(state, covariance,
                    [([0., 0., 0., 1., *sensitivity], residual, steering_std**2)])
                pose, scale, drive_calibration = posterior[:3], posterior[3], posterior[4:]
                if trace_updates:
                    delta = posterior-state
                    updates.append(dict(kind='steering_scale', face_ids=[], innovation=float(residual),
                                        sigma=float(steering_std), delta_map=delta[:3].tolist(),
                                        delta_j4_scale=float(delta[3]), window_end_s=float(end), ready_s=float(ready)))
            if trace_updates:
                update_trace.append(updates)
            associations.append(used)
            if j4_scale_model is not None:
                scales.append(float(scale))
                scale_std.append(float(np.sqrt(covariance[3, 3])))
            if steering_observations is not None:
                bias_history.append(float(drive_calibration[0]))
                if len(drive_calibration) == 2:
                    speed_bias_history.append(float(drive_calibration[1]))
            poses.append(pose.copy())
            ranks.append(rank)
            observed.append(heading)
            previous = odom
        result = dict(t=data['t'],amcl=poses,supported_axes=ranks,heading_observed=observed, face_ids=associations)
        if j4_scale_model is not None:
            result.update(j4_scale=scales, j4_scale_std=scale_std, j4_scale_lifetime_s=lifetime_s)
        if steering_observations is not None:
            result['steering_zero_error_rad'] = bias_history
        if speed_bias_history:
            result['drive_speed_error_fraction'] = speed_bias_history
        if trace_updates:
            result['updates'] = update_trace
        return result
