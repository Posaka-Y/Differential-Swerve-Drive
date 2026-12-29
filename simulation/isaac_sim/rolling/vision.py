"""AK-camera observations down to contact. No ball pose or simulator ID is an input.

When the nozzle hides most of the sphere the bottom edge is still visible.
For every column, take the *bottom* colour transition, avoiding the inner
edge against the nozzle. Fit a known-radius sphere at a specified depth.
The floor and the lip are separate hypotheses during a small test lift.
"""

import itertools
from dataclasses import dataclass

import cv2
import numpy as np
from camera_four_ball import lens_pose
from fast_four_ball import BASE_Z
from perception.ak_camera import world_slopes
from perception.circle_detector import BALL_HSV
from perception.occluded_ball import RADIUS_M, locate
from pickup_descent_gate import interpolate_odom_pose, nozzle_in_odom

from .sequence import Exposure


@dataclass(frozen=True)
class Arc:
    xy: np.ndarray
    scatter: float  # 75th percentile distance from the tangent rays [m]


def edges(rgb, color):
    """One lower silhouette per component, in calibrated camera coordinates."""
    if rgb.shape != (760, 1344, 3) or rgb.dtype != np.uint8:
        raise ValueError("1344x760 RGB8 exposure required")
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    mask = np.zeros(hsv.shape[:2], np.uint8)
    for low, high in BALL_HSV[color]:
        mask |= cv2.inRange(hsv, low, high)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    mask = cv2.morphologyEx(cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel), cv2.MORPH_CLOSE, kernel)
    for contour in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
        x, y = contour[:, 0].T
        if len(x) < 160 or y.max() >= 757 or x.min() <= 2 or x.max() >= 1341:
            continue
        bottom = np.full(mask.shape[1], -1)
        np.maximum.at(bottom, x, y)
        cols = np.flatnonzero(bottom >= 0)
        if len(cols) < 100:
            continue
        slopes = world_slopes(np.column_stack((cols, bottom[cols] + 0.5)), 2)
        rays = np.column_stack((slopes, np.ones(len(cols))))
        yield rays / np.linalg.norm(rays, axis=1)[:, None]


def fit(rays, depth, prior):
    """XY in image-right/down axes. Reject short, ill-conditioned or non-spherical edges."""
    if not np.isfinite(depth) or depth <= RADIUS_M:
        return None
    center = np.array([*prior, depth], dtype=float)
    if not np.all(np.isfinite(center)):
        return None
    for limit in (0.035, 0.035, 0.006, 0.003, 0.0015, 0.0015):
        delta = center - (rays @ center)[:, None] * rays
        lengths = np.linalg.norm(delta, axis=1)
        residual = lengths - RADIUS_M
        valid = (np.abs(residual) < limit) & (lengths > 1e-6)
        if np.count_nonzero(valid) < max(90, len(rays) * 0.85):
            return None
        jac = delta[valid, :2] / lengths[valid, None]
        shift, _, _, singular = np.linalg.lstsq(jac, residual[valid], rcond=None)
        if singular[-1] < singular[0] / 3.2:
            return None
        center[:2] -= shift
    scatter = float(np.percentile(abs(residual), 75))
    if scatter > 0.00042 or np.linalg.norm(shift) > 0.0001:
        return None
    return Arc(center[:2], scatter)


def measure(rgb, color, lens, axes, tip, *, tracked=False):
    """Return own-colour odom XYs and visual evidence that a ball rose with the lip.

    lens, axes and tip are FK *at exposure*, in odom. tip is the expected
    centre of a seated ball. Never declare a lift from a contact-height frame.
    The close-up fit is local to the nozzle and cannot acquire a new target.
    """
    gap = float(tip[2] - RADIUS_M)
    right, up, back = axes
    if not np.isfinite([*lens, *axes.ravel(), *tip]).all() or back[2] < 0.9999:
        return [], False
    floor = []
    for (x, y), _ in locate(rgb, lens[2], color):
        ray = right * x - up * y - back
        xy = (lens + ray * ((RADIUS_M - lens[2]) / ray[2]))[:2]
        # Keep other balls as ambiguity evidence even near contact.
        if not tracked or gap >= 0.055 or np.linalg.norm(xy - tip[:2]) >= 0.030:
            floor.append(xy)
    # The ray basis is vertical (tilt already removed by world_slopes).
    prior = np.array([right @ (tip - lens), -up @ (tip - lens)])
    raised = 0
    for rays in edges(rgb, color):
        ground = fit(rays, lens[2] - RADIUS_M, prior)
        if tracked and ground is not None and np.linalg.norm(ground.xy - prior) < 0.030:
            xy = (lens + right * ground.xy[0] - up * ground.xy[1] - back * (lens[2] - RADIUS_M))[:2]
            if all(np.linalg.norm(p - xy) > 0.010 for p in floor):
                floor.append(xy)
        if gap >= 0.016:
            lip = fit(rays, lens[2] - tip[2], prior)
            if (
                lip is not None
                and np.linalg.norm(lip.xy - prior) <= 0.0045
                and lip.scatter < 0.00030
                and (ground is None or ground.scatter > lip.scatter + 0.00015)
            ):
                raised += 1
    return floor, raised == 1


def camera_exposure(
    robot, rgb, color, stamp, history, joints, generation, *, bias=(0.0, 0.0), tracked=False, seat_shift=0.0
):
    """Project from bracketed odom and arm feedback on the same clock.

    joints contains (stamp, generation, [theta, z, r]) with continuous
    URDF theta. Missing poses give a negative observation, never a reused pose.
    """

    def bracket(rows):
        return any(a <= stamp <= b and 0.0 < b - a <= 0.020001 for a, b in itertools.pairwise(rows))

    invalid = Exposure(stamp, generation, (), np.full(2, np.nan), float("nan"))
    if not history or history[-1].generation != generation or not bracket([o.stamp for o in history]):
        return invalid
    base = interpolate_odom_pose(history, stamp, generation)
    if base is None or not joints or joints[-1][1] != generation:
        return invalid
    for (a, ga, qa), (b, gb, qb) in itertools.pairwise(joints):
        if a <= stamp <= b and 0 < b - a <= 0.020001 and ga == gb == generation:
            q = np.asarray(qa) + (np.asarray(qb) - qa) * ((stamp - a) / (b - a))
            if q.shape != (3,) or not np.isfinite(q).all():
                return invalid
            lens, axes = lens_pose(robot, np.r_[base.x, base.y, base.yaw, q])
            local = robot.tip(q)
            tip = np.r_[nozzle_in_odom(local[:2], base), BASE_Z + local[2] - seat_shift]
            lens[:2] += bias
            points, raised = measure(rgb, color, lens, axes, tip, tracked=tracked)
            return Exposure(stamp, generation, tuple(points), tip[:2], float(tip[2] - RADIUS_M), raised)
    return invalid
