"""Shared provisional AK-Camera intrinsics, in native pixel coordinates."""
from functools import lru_cache
import numpy as np

SIZE = (2688, 1520)
CENTER = (np.array(SIZE)-1)/2
FOCAL = 1469.0
K1, K2 = -.08588034, .05206947


def correction(p):
    r2 = np.minimum(np.sum(p*p, axis=-1, keepdims=True)/1344**2, 1.34)
    return 1 + r2*(K1+K2*r2)


def slopes(pixels, divisor=1):
    p = (np.asarray(pixels)+.5)*divisor-.5-CENTER
    return p*correction(p)/FOCAL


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
