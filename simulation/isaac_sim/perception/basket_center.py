"""Estimate the centre of a horizontal silver basket rim, including off-screen centres."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from .ak_camera import world_slopes
from .circle_detector import fit_circle
from .floor_balls import rays


def refine(points, center, radius):
    # Constrain the partially observed arc using the known outer radius.
    for _ in range(5):
        delta = points-center
        dist = np.linalg.norm(delta, axis=1)
        if dist.min() < 1e-6:
            return None
        center = center + np.linalg.lstsq(delta/dist[:, None], dist-radius, rcond=None)[0]
    return center


def locate_basket(bgr, height_mm=524.4, rim_height_mm=350., diameter_mm=295., *, segments=None, fast=False, reduced=False, use_z_calib=False):
    divisor = 2 if reduced else 1
    if bgr.shape != (1520//divisor, 2688//divisor, 3) or bgr.dtype != np.uint8:
        raise ValueError('expected 2688x1520 uint8 BGR')
    depth = height_mm-rim_height_mm
    radius = diameter_mm/2
    if not np.isfinite([depth, radius, rim_height_mm]).all() or min(depth, radius, rim_height_mm) <= 0:
        raise ValueError('camera must be above a positive-size basket')
    scale = 4 if fast else 2
    small = cv2.resize(bgr, (2688//scale, 1520//scale), interpolation=cv2.INTER_AREA)
    white = np.percentile(small[::8, ::8], 95, axis=(0, 1))
    gain = np.clip(200 / np.maximum(white, 1), .6, 3.)
    small = cv2.transform(small, np.diag(gain.astype(np.float32)))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5,5), .85 if fast else 1.3), 24, 65)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    def project(px_xy):
        if use_z_calib:
            return depth * world_slopes(px_xy)
        v = rays(px_xy)
        return depth * v[:, :2] / v[:, 2:]
    seeds = []
    for con in contours:
        if len(con) < 280//scale:
            continue
        points = project(con[:, 0]*scale+(scale-1)/2)
        if np.linalg.norm(np.ptp(points, axis=0)) < .6*radius:
            continue
        center, r = fit_circle(points)
        if abs(r-radius) > .2*radius:
            continue
        center = refine(points, center, radius)
        if center is None or np.percentile(abs(np.linalg.norm(points-center, axis=1)-radius), 90) > 1.6:
            continue
        seeds.append(center)
    if not seeds:
        return None
    # Search for a second, concentric edge inside the lip. Count each
    # angular sector only once even when Canny follows both sides of a line.
    y, x = np.nonzero(edges)
    points = project(np.column_stack((x, y))*scale+(scale-1)/2)
    neutral = np.ptp(small[y,x], axis=1) < 55
    best = None
    for center in seeds:
        delta = points-center
        gap = radius-np.linalg.norm(delta, axis=1)
        bins = (np.degrees(np.arctan2(delta[:,1], delta[:,0])) % 360).astype(int)
        outer = (abs(gap) < 1.25) & neutral
        inner = (gap > 4) & (gap < 10) & neutral
        paired = (np.bincount(bins[outer], minlength=360) >= 4//scale) & (np.bincount(bins[inner], minlength=360) >= 4//scale)
        if paired.sum() < 40:
            continue
        # A chassis bracket can mimic the rim. Reject dense mechanical edges
        # behind a flat strip lacking the rolled lip highlight.
        interior = np.bincount(bins[(gap > 10) & (gap < 30)], minlength=360)
        highlight = np.bincount(bins[(gap > 2) & (gap < 4)], minlength=360)
        if np.mean(interior[paired] >= 12//scale) > .85 and np.mean(highlight[paired] > 0) < .60:
            continue
        support = int(paired.sum())
        outside = np.unique(bins[(gap < -2) & (gap > -7) & neutral]).size
        score = support - .35*outside
        if best is None or score > best[0]:
            best = score, center, support, paired
    if best is None:
        return None
    _, (right, down), support, paired = best
    if segments is not None:
        segments.extend(paired.tolist())
    return dict(image_up_mm=round(float(-down), 2), image_left_mm=round(float(-right), 2),
                paired_arc_deg=support)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--height-mm', type=float, default=524.4)
    parser.add_argument('--rim-height-mm', type=float, default=350.)
    parser.add_argument('--diameter-mm', type=float, default=295.)
    args = parser.parse_args()
    image = cv2.imread(str(args.image))
    if image is None:
        parser.error('cannot read image')
    print(json.dumps(locate_basket(image, args.height_mm, args.rim_height_mm, args.diameter_mm)))
