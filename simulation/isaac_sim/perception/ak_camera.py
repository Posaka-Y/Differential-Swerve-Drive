"""Shared AK-Camera intrinsics and Z-sweep extrinsics (2026-12-16 real Z-ArUco calibration)."""
from functools import lru_cache
import math
import numpy as np

SIZE = (2688, 1520)
CENTER = (np.array(SIZE)-1)/2
FOCAL = 1469.0
K1, K2 = -.08588034, .05206947

# 2026-12-16 7-height Z-sweep ArUco bundle adjustment (Z=20..349 mm, 27 markers / 108 corners):
#   - Floor XY drift across 330 mm Z travel: 4.1-4.8 mm -> 0.63-0.86 mm (RMSE 1.325 px).
#   - Use camera_height_mm(z_rel_mm) and world_slopes() when Z encoder height is available.
Z_CALIB_CENTER = np.array([1345.26, 781.34])
Z_CALIB_FOCAL = 1420.66
Z_CALIB_K1, Z_CALIB_K2 = -0.107900, 0.074337
H0_MM = 158.51       # Lens height above floor at Z_min = 0 mm (J503 lower limit)
H_TOP_MM = 518.01    # Lens height above floor at Z_max = 359.5 mm (J504 upper limit)
TILT_RX_RAD = math.radians(-0.313)
TILT_RY_RAD = math.radians(0.851)


def _rot_xy(rx, ry):
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    return np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]]) @ np.array(
        [[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]]
    )


R_CAM_FROM_RAIL = _rot_xy(TILT_RX_RAD, TILT_RY_RAD)


def camera_height_mm(z_rel_mm):
    """Return lens height above floor (mm) given Z travel above lower limit J503 (mm)."""
    return H0_MM + float(z_rel_mm)


def correction(p):
    r2 = np.minimum(np.sum(p*p, axis=-1, keepdims=True)/1344**2, 1.34)
    return 1 + r2*(K1+K2*r2)


def slopes(pixels, divisor=1):
    p = (np.asarray(pixels)+.5)*divisor-.5-CENTER
    return p*correction(p)/FOCAL


def world_slopes(pixels, divisor=1):
    """Return Z-sweep calibrated, tilt-corrected (dx/dZ, dy/dZ) rays in vertical rail frame."""
    p = (np.asarray(pixels)+.5)*divisor-.5-Z_CALIB_CENTER
    r2 = np.minimum(np.sum(p*p, axis=-1, keepdims=True)/1344.0**2, 1.34)
    s = p*(1.0 + r2*(Z_CALIB_K1 + Z_CALIB_K2*r2))/Z_CALIB_FOCAL
    rays = np.concatenate([s, np.ones(s.shape[:-1] + (1,))], axis=-1)
    w = rays @ R_CAM_FROM_RAIL
    return w[..., :2] / w[..., 2:3]


def pixels(xy_over_depth, divisor=1):
    ideal = np.asarray(xy_over_depth)*FOCAL
    p = ideal
    for _ in range(6):
        p = ideal/correction(p)
    return (p+CENTER+.5)/divisor-.5


@lru_cache(maxsize=2)
def render_maps(width, height):
    divisor = SIZE[0]/width
    if height*divisor != SIZE[1]:
        raise ValueError('AK image aspect ratio required')
    y, x = np.indices((height, width), dtype=np.float32)
    x -= (width-1)/2
    y -= (height-1)/2
    r2 = (x*x+y*y)*(divisor/1344)**2
    gain = 1+r2*(K1+K2*r2)
    return x*gain+(width-1)/2, y*gain+(height-1)/2


def distort(image):
    """Sample a pinhole render at the undistorted location of each sensor pixel."""
    import cv2
    return cv2.remap(image, *render_maps(image.shape[1], image.shape[0]), cv2.INTER_LINEAR)
