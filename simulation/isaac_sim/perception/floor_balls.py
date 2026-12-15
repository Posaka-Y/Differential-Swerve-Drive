"""Estimate floor-ball offsets in mm from a downward AK-Camera. No actuator I/O."""
import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np

RADIUS = 32.5
FOCAL = 1469.0  # provisional, upper-stop 95 mm target
CENTER = np.array([1343.5, 759.5])


def rays(pixels):
    # Inverse radial fit from the two horizontal ruler placements.
    p = pixels - CENTER
    r2 = np.sum(p*p, axis=1) / 1344**2
    scale = 1 - .08588034*r2 + .05206947*r2**2
    v = np.column_stack([p * scale[:, None] / FOCAL, np.ones(len(p))])
    return v / np.linalg.norm(v, axis=1)[:, None]


def sphere_axis(points, depth):
    # Unit rays tangent to a sphere lie on a small circle on the unit sphere.
    v = rays(points)
    keep = np.ones(len(v), bool)
    for _ in range(3):
        u = v[keep]
        axis = np.linalg.eigh(np.cov(u.T))[1][:, 0]
        if axis[2] < 0:
            axis = -axis
        angle = np.arccos(np.clip(v @ axis, -1, 1))
        radius = np.median(angle[keep])
        keep = np.abs(angle-radius) < .09*radius
        if keep.mean() < .65:
            return
    if axis[2] <= 0 or abs(depth*np.sin(radius)/axis[2] - RADIUS) > 5:
        return
    tangent = v[keep, :2]/v[keep, 2:] - axis[:2]/axis[2]
    bins = np.histogram(np.arctan2(tangent[:, 1], tangent[:, 0]), 24, (-np.pi, np.pi))[0]
    if np.count_nonzero(bins) < 21:
        return
    return depth*axis[:2]/axis[2]


def locate(bgr, height_mm=524.4, pose=None, *, contours=None):
    """pose = (base X, base Y, yaw of image up in degrees), +X forward, +Y left."""
    if bgr.shape != (1520, 2688, 3) or bgr.dtype != np.uint8:
        raise ValueError("expected native 2688x1520 uint8 BGR")
    if not np.isfinite(height_mm) or height_mm <= 2*RADIUS:
        raise ValueError("camera height must exceed ball diameter")
    if pose is not None:
        x, y, yaw = pose
        if not np.isfinite(pose).all():
            raise ValueError("invalid camera pose")
        c, s = np.cos(np.deg2rad(yaw)), np.sin(np.deg2rad(yaw))
    depth = height_mm-RADIUS
    radius = FOCAL*RADIUS/depth
    # A second pass removes global colour casts. Never replace a valid raw
    # detection with one based on a potentially coloured floor.
    result = _detect(bgr, depth, radius)
    if len({color for color, _, _ in result}) < 2:
        white = np.percentile(bgr[::12, ::12], 96, axis=(0, 1))
        gain = np.clip(np.mean(white)/np.maximum(white, 1), .55, 1.9)
        if np.max(abs(gain-1)) > .06:
            balanced = cv2.transform(bgr, np.diag(gain.astype(np.float32)))
            for color, xy, contour in _detect(balanced, depth, radius):
                if not any(np.linalg.norm(xy-other) < 2*RADIUS for _, other, _ in result):
                    result.append((color, xy, contour))
    rows = []
    for color, (right, down), contour in result:
        if contours is not None:
            contours.append(contour)
        row = dict(color=color, image_up_mm=round(float(-down), 2),
                   image_left_mm=round(float(-right), 2))
        if pose is not None:
            row.update(dx_mm=round(float(x-c*down+s*right), 2),
                       dy_mm=round(float(y-s*down-c*right), 2))
        rows.append(row)
    return rows


def _detect(bgr, depth, radius):
    # Use high chroma for support, wider hue/saturation for shadowed boundaries.
    h, sat, val = cv2.split(cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV))
    result = []
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    for color, hue, core in [
        ('red', (h <= 14) | (h >= 166), (h <= 10) | (h >= 170)),
        ('blue', (h >= 94) & (h <= 138), (h >= 100) & (h <= 132)),
    ]:
        mask = (hue & (sat >= 60) & (val >= 28)).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        for contour in contours:
            l, t, w, b = cv2.boundingRect(contour)
            if l <= 1 or t <= 1 or l+w >= 2687 or t+b >= 1519:
                continue
            if min(w,b) < 1.5*radius or max(w,b) > 4.6*radius:
                continue
            region = np.s_[t:t+b, l:l+w]
            inside = cv2.drawContours(np.zeros((b,w), np.uint8), [contour], -1, 1, -1, offset=(-l,-t))
            support = core[region] & (sat[region] >= 100) & (val[region] >= 40)
            if np.sum(inside & support) < .32*inside.sum():
                continue
            xy = sphere_axis(contour[:, 0], depth)
            if xy is None:
                # A dark reflection or a shadow can join the silhouette.
                # Retry inside this component using its own brightness range.
                bright = np.percentile(val[region][inside != 0], 90)
                local = inside & support & (val[region] >= .52*bright)
                local = cv2.morphologyEx(local, cv2.MORPH_OPEN, kernel)
                parts, _ = cv2.findContours(local, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE,
                                             offset=(l, t))
                if not parts:
                    continue
                contour = max(parts, key=cv2.contourArea)
                if cv2.contourArea(contour) < .5 * np.pi * radius**2:
                    continue
                xy = sphere_axis(contour[:, 0], depth)
                if xy is None:
                    continue
            result.append((color, xy, contour))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path, help='image or live directory of numbered JPEGs')
    parser.add_argument('--frames', type=int, default=1)
    parser.add_argument('--height-mm', type=float, default=524.4)
    parser.add_argument('--pose', type=float, nargs=3, metavar=('X_MM','Y_MM','YAW_DEG'))
    args = parser.parse_args()
    if args.frames < 1 or (args.frames > 1 and not args.image.is_dir()):
        parser.error('multiple frames require a live directory')
    previous = None
    for _ in range(args.frames):
        path = args.image
        if path.is_dir():
            deadline = time.monotonic()+2
            while True:
                files = sorted(path.glob('*.jpg'))
                if len(files) >= 2 and files[-2] != previous and time.time()-files[-2].stat().st_mtime < 1:
                    path = files[-2]
                    break
                if time.monotonic() > deadline:
                    parser.error('no fresh camera frame')
                time.sleep(.01)
        previous = path
        image = cv2.imread(str(path))
        if image is None:
            parser.error('cannot read image')
        balls = locate(image, args.height_mm, args.pose)
        print(json.dumps(dict(frame=path.name, balls=balls), allow_nan=False), flush=True)


if __name__ == '__main__':
    main()
