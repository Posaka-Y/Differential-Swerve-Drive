"""Centre of a floor ball from its visible edge, for frames where the suction nozzle covers part of it.

The ball radius and the lens height are known, so an arc is enough: every edge ray makes the same
angle with the ray to the centre. Rays use the 2026-12-16 lens calibration (ak_camera.world_slopes).
"""

import cv2
import numpy as np

from .ak_camera import world_slopes
from .circle_detector import BALL_HSV

RADIUS_M = 0.0325
TOLERANCE = 0.0035  # edge scatter as an angle [rad], 2.5 px in the 1344 px image
MIN_ARC = 0.40  # share of the full outline that must be seen
BINS = 36


def _unit(v):
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def _angle(axis, depth):
    """Half angle of the ball outline around a unit axis."""
    return np.arcsin(np.clip(RADIUS_M * axis[..., 2] / depth, 0, 1))


def fit(rays, depth, rng, tries=300):
    """Unit axis to the centre, inlier mask and outline share, or None."""
    pairs = rays[rng.integers(0, len(rays), (tries, 2))]
    middle = _unit(pairs.sum(axis=1))
    half = np.arccos(np.clip(np.sum(pairs[:, 0] * middle, axis=1), -1, 1))
    rho = _angle(middle, depth)
    use = (half > 0.25 * rho) & (half < 0.98 * rho)
    if not use.any():
        return None
    a, b, middle, half, rho = pairs[use, 0], pairs[use, 1], middle[use], half[use], rho[use]
    side = _unit(np.cross(a, b))
    shift = np.arccos(np.clip(np.cos(rho) / np.cos(half), -1, 1))[:, None]
    axes = np.vstack([np.cos(shift) * middle + s * np.sin(shift) * side for s in (1, -1)])
    off = np.arccos(np.clip(axes @ rays.T, -1, 1)) - _angle(axes, depth)[:, None]
    axis = axes[np.argmax(np.sum(np.abs(off) < TOLERANCE, axis=1))]
    for _ in range(6):  # least squares on the tangent plane
        off = np.arccos(np.clip(rays @ axis, -1, 1)) - _angle(axis, depth)
        keep = np.abs(off) < TOLERANCE
        if keep.sum() < 20:
            return None
        out = rays[keep] - (rays[keep] @ axis)[:, None] * axis
        out = _unit(out)
        basis = np.linalg.svd(axis[None])[2][1:]
        step = np.linalg.lstsq(out @ basis.T, off[keep], rcond=None)[0]
        axis = _unit(axis + step @ basis)
    basis = np.linalg.svd(axis[None])[2][1:]
    turn = np.arctan2(*(out @ basis.T).T)
    share = np.count_nonzero(np.histogram(turn, BINS, (-np.pi, np.pi))[0]) / BINS
    return axis, keep, share


def locate(rgb, lens_height_m, color="red"):
    """[(right/depth, down/depth), share of outline] for each ball of one colour in a 1344x760 RGB image."""
    if rgb.shape != (760, 1344, 3):
        raise ValueError("expected a 1344x760 RGB image")
    depth = lens_height_m - RADIUS_M
    if depth <= RADIUS_M:
        raise ValueError("lens too low")
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    mask = np.zeros(hsv.shape[:2], np.uint8)
    for low, high in BALL_HSV[color]:
        mask |= cv2.inRange(hsv, low, high)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    mask = cv2.morphologyEx(cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel), cv2.MORPH_CLOSE, kernel)
    rng = np.random.default_rng(0)
    found = []
    for contour in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
        p = contour[:, 0]
        p = p[(p[:, 0] > 2) & (p[:, 1] > 2) & (p[:, 0] < 1341) & (p[:, 1] < 757)]
        if len(p) < 60:
            continue
        s = world_slopes(p, 2)
        result = fit(_unit(np.column_stack((s, np.ones(len(s))))), depth, rng)
        if result and result[2] >= MIN_ARC:
            axis, _, share = result
            found.append((axis[:2] / axis[2], share))
    return found
