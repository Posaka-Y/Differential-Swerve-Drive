"""Camera + odometry ball holding (04b) and the descent start gate (05).

Pure computations without Isaac Sim. The stationary frame is odom; in simulation
field == odom. A ball observed at exposure time ``t_img`` is held in odom using the
base pose interpolated within one odometry generation, then re-expressed in the
base frame at control time ``t_ctrl`` with ``predict_odom_pose``.
"""
from dataclasses import dataclass
import math
from pathlib import Path
import sys

import numpy as np

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from tools.localization.core import Odom, Pose, predict_odom_pose, rotate  # noqa: E402

from ball_pickup import Frame, floor_candidates  # noqa: E402

__all__ = ['DescentGate', 'GateResult', 'OdomBall', 'REASONS', 'Odom', 'Pose',
           'interpolate_odom_pose', 'hold_balls_in_odom', 'control_pose',
           'suction_target_in_base', 'nozzle_in_odom', 'relative_speed']


# --- 04b: camera + odometry ---------------------------------------------------

def interpolate_odom_pose(history, t_img, generation=None):
    """Base pose in odom at ``t_img`` by linear interpolation between the two
    consecutive history samples that bracket it.

    ``history`` is a stamp-ordered sequence of ``Odom``. Both samples must carry a
    valid pose and the same generation (the latest one when ``generation`` is None).
    Outside the history, across a generation change or next to an invalid pose the
    result is None: no extrapolation is performed.
    """
    if not history or not math.isfinite(t_img):
        return None
    if generation is None:
        generation = history[-1].generation

    def usable(sample):
        return sample.pose is not None and sample.generation == generation

    for sample in history:
        if sample.stamp == t_img:
            return sample.pose if usable(sample) else None
    for a, b in zip(history, history[1:]):
        if a.stamp < t_img < b.stamp:
            if not (usable(a) and usable(b)):
                return None
            f = (t_img - a.stamp) / (b.stamp - a.stamp)
            dyaw = math.remainder(b.pose.yaw - a.pose.yaw, math.tau)
            return Pose(a.pose.x + f*(b.pose.x - a.pose.x),
                        a.pose.y + f*(b.pose.y - a.pose.y),
                        a.pose.yaw + f*dyaw)
    return None


def pose_matrix(pose):
    """Planar odom_T_base as a 4x4 homogeneous transform (z unchanged)."""
    c, s = math.cos(pose.yaw), math.sin(pose.yaw)
    matrix = np.eye(4)
    matrix[:2, :2] = [[c, -s], [s, c]]
    matrix[:2, 3] = pose.x, pose.y
    return matrix


@dataclass(frozen=True)
class OdomBall:
    position: np.ndarray  # Ball centre in odom at exposure.
    stamp: float  # Exposure time t_img on the odometry clock.
    generation: tuple[int, int, int]


def hold_balls_in_odom(rgb, t_img, base_T_link, history, color, center_z, generation=None):
    """Detect balls in an exposure and hold their centres in odom.

    ``base_T_link`` is r_link_3 in the base frame at ``t_img`` (forward kinematics).
    Returns a list of ``OdomBall`` or None when the base pose at ``t_img`` is
    unavailable (out of range, generation mismatch or invalid pose -> stale).
    """
    if not history:
        return None
    if generation is None:
        generation = history[-1].generation
    pose = interpolate_odom_pose(history, t_img, generation)
    if pose is None:
        return None
    frame = Frame(rgb=rgb, stamp=t_img, link=pose_matrix(pose) @ np.asarray(base_T_link))
    return [OdomBall(np.asarray(p, dtype=float), t_img, generation)
            for p in floor_candidates(frame, color, center_z)]


def control_pose(history, t_ctrl, generation, *, latency_s=0., drift=None, recovering=False):
    """Base pose in odom at control time via ``predict_odom_pose``.

    Uses the latest contiguous run of valid samples of ``generation`` at or before
    the query. ``latency_s`` evaluates the pose that much earlier (an uncompensated
    delay) and ``drift`` (a ``Pose`` in odom) is composed on top to inject drift.
    """
    query = t_ctrl - latency_s
    run = []
    for sample in reversed(history):
        if sample.stamp > query:
            if run:
                break
            continue
        if sample.pose is None or sample.generation != generation:
            break
        run.append(sample)
    if not run:
        return None
    run.reverse()
    stamps = np.array([s.stamp for s in run])
    if np.any(np.diff(stamps) <= 0):
        return None
    poses = np.array([[s.pose.x, s.pose.y, s.pose.yaw] for s in run])
    x, y, yaw = predict_odom_pose(stamps, poses, query, body_twist=run[-1].body_twist,
                                  recovering=recovering)
    pose = Pose(float(x), float(y), float(yaw))
    return pose if drift is None else drift.compose(pose)


def suction_target_in_base(ball, history, t_ctrl, *, latency_s=0., drift=None, recovering=False):
    """Base-frame XY of the held ``OdomBall`` at control time (suction target).

    None when the odometry generation changed or no valid pose exists (stale).
    """
    pose = control_pose(history, t_ctrl, ball.generation, latency_s=latency_s, drift=drift,
                        recovering=recovering)
    if pose is None:
        return None
    return rotate(np.asarray(ball.position[:2]) - (pose.x, pose.y), -pose.yaw)


def nozzle_in_odom(nozzle_base_xy, pose):
    """Suction port XY from forward kinematics (base frame) expressed in odom."""
    return np.array((pose.x, pose.y)) + rotate(np.asarray(nozzle_base_xy, dtype=float), pose.yaw)


# --- 05: descent start gate ---------------------------------------------------

REASONS = ('ok', 'holding', 'pos_error', 'rel_speed', 'stale', 'non_monotonic',
           'no_match', 'ambiguous', 'clearance', 'gap')


@dataclass(frozen=True)
class GateResult:
    permit: bool
    reason: str
    held_s: float


def relative_speed(times, offsets):
    """Least-squares slope magnitude of XY offsets over time (needs >= 3 samples)."""
    t = np.asarray(times, dtype=float)
    e = np.asarray(offsets, dtype=float)
    if len(t) < 3:
        return None
    t = t - t.mean()
    denominator = float(t @ t)
    if denominator <= 0:
        return None
    slope = t @ (e - e.mean(axis=0)) / denominator
    return float(np.linalg.norm(slope))


class DescentGate:
    """Non-latching gate that permits descent once every condition held continuously.

    Call ``update`` at the 100 Hz control rate. ``stamp`` is the exposure time of the
    observation in use; with a 20 Hz camera the previous valid frame is referenced
    again with ``is_new_frame=False`` and the same ``stamp``. ``matches`` are the odom
    ball candidates associated with the target, ``nozzle_xy`` is the suction port XY
    in odom (forward kinematics + odometry) and ``clearance_m`` the external margin.
    ``min_margin_m`` defaults to 0 (no penetration); set the project margin explicitly.
    """

    def __init__(self, *, vel_tol_mps, pos_tol_m=.005, hold_duration_s=.10, max_gap_s=.02,
                 max_age_s=.10, min_margin_m=0.):
        self.vel_tol_mps = float(vel_tol_mps)
        self.pos_tol_m = pos_tol_m
        self.hold_duration_s = hold_duration_s
        self.max_gap_s = max_gap_s
        self.max_age_s = max_age_s
        self.min_margin_m = min_margin_m
        self.prev_now = None
        self.prev_stamp = None
        self._reset()

    def _reset(self):
        self.start = None
        self.samples = []

    def _fail(self, reason):
        self._reset()
        return GateResult(False, reason, 0.)

    def _check_time(self, now, stamp, is_new_frame):
        if not (math.isfinite(now) and math.isfinite(stamp)):
            return 'non_monotonic'
        if self.prev_now is not None and now <= self.prev_now:
            return 'non_monotonic'  # prev_now keeps the latest valid control time.
        gap = None if self.prev_now is None else now - self.prev_now
        self.prev_now = now
        if gap is not None and gap > self.max_gap_s:
            return 'gap'
        if self.prev_stamp is not None and (is_new_frame or stamp != self.prev_stamp):
            if stamp <= self.prev_stamp:
                return 'non_monotonic'  # Regressed or duplicated new frame.
        if self.prev_stamp is None or stamp > self.prev_stamp:
            self.prev_stamp = stamp
        # Held frames keep their exposure stamp; reuse never extends freshness.
        if not 0 <= now - stamp <= self.max_age_s:
            return 'stale'
        return None

    def update(self, now, stamp, is_new_frame, matches, nozzle_xy, clearance_m):
        reason = self._check_time(now, stamp, is_new_frame)
        if reason:
            return self._fail(reason)
        if len(matches) == 0:
            return self._fail('no_match')
        if len(matches) > 1:
            return self._fail('ambiguous')
        if clearance_m is None or not clearance_m >= self.min_margin_m:
            return self._fail('clearance')
        ball = matches[0]
        ball_xy = np.asarray(getattr(ball, 'position', ball), dtype=float)[:2]
        offset = np.asarray(nozzle_xy, dtype=float)[:2] - ball_xy
        if not float(np.linalg.norm(offset)) <= self.pos_tol_m:
            return self._fail('pos_error')
        self.samples.append((now, offset))
        window = now - self.hold_duration_s - 1e-9
        self.samples = [s for s in self.samples if s[0] >= window]
        speed = relative_speed(*zip(*self.samples)) if len(self.samples) >= 3 else None
        if speed is not None and not speed <= self.vel_tol_mps:
            return self._fail('rel_speed')
        if self.start is None:
            self.start = now
        held = now - self.start
        if speed is not None and held >= self.hold_duration_s - 1e-9:
            return GateResult(True, 'ok', held)
        return GateResult(False, 'holding', held)
