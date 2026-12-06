"""Single-ball pickup sequencer for a level floor. All coordinates in metres.

The stationary frame is odom (in simulation field == odom). Ball positions are
held in odom so base motion between exposure and control does not move them.
"""
from dataclasses import dataclass
from math import hypot, radians, tan

import numpy as np

from perception.circle_detector import detect_supply_balls
from upper_camera import CAMERA_TO_LINK_USD, DIAGONAL_FOV_DEG

# Association radius for re-identifying the target ball in the stationary frame.
TARGET_MATCH_RADIUS_M = 0.025


@dataclass
class Frame:
    rgb: np.ndarray
    stamp: float
    # r_link_3 in the stationary frame (odom; field == odom in simulation) at
    # exposure, column-vector convention.
    link: np.ndarray


def floor_candidates(frame, color, center_z):
    """Intersect each RGB centre ray with the known floor-ball centre plane."""
    camera = frame.link @ np.array(CAMERA_TO_LINK_USD).reshape(4, 4).T
    h, w = frame.rgb.shape[:2]
    focal = hypot(w, h) / (2 * tan(radians(DIAGONAL_FOV_DEG) / 2))
    result = []
    for candidate in detect_supply_balls(frame.rgb):
        if candidate['color'] != color:
            continue
        u, v = candidate['center_px']
        radius = candidate['radius_px']
        if min(u, v, w-1-u, h-1-v) <= radius+1:
            continue
        ray = camera[:3, :3] @ [(u-(w-1)/2)/focal, ((h-1)/2-v)/focal, -1]
        if ray[2] < -1e-6:
            distance = (center_z-camera[2, 3])/ray[2]
            if distance > 0:
                result.append(camera[:3, 3] + distance*ray)
    return result


class PickupStopped(RuntimeError):
    pass


def nearest_candidate(points, base_xy):
    return min(points, key=lambda p: np.linalg.norm(p[:2]-base_xy))


def target_matches(points, target):
    """Associate in the stationary frame (odom; field == odom in simulation);
    zero or multiple hits inhibit pickup."""
    return [p for p in points if np.linalg.norm(p-target) <= TARGET_MATCH_RADIUS_M]


def pickup(io, color):
    """Blocking single request. Adapter steps return on arrival or raise on loss of
    permission, timeout or interruption. XY search/reposition keep Z at search_z.
    capture() supplies a new exposure and its synchronized arm/base transform.
    """
    if color not in ('red', 'blue'):
        raise ValueError('Choose red or blue')
    target = None
    last_stamp = -float('inf')

    def observe():
        nonlocal last_stamp
        frame = io.capture()
        if not (last_stamp < frame.stamp and 0 <= io.now-frame.stamp <= .10):
            raise PickupStopped('camera frame stale')
        last_stamp = frame.stamp
        return floor_candidates(frame, color, io.ball_radius)

    def reacquire():
        matches = target_matches(observe(), target)
        if len(matches) != 1:
            raise PickupStopped('target lost or ambiguous after stopping')
        return matches[0]

    try:
        io.raise_to_search()
        while True:
            candidates = observe()
            if candidates:
                target = nearest_candidate(candidates,io.base_xy)
                break
            if not io.scan_step():
                break
        if target is None:
            raise PickupStopped('search ended without a ball')
        io.stop_base()
        target = reacquire()
        route = io.plan_catch(target)
        if not route:
            io.reposition(target)
            io.stop_base()
            target = reacquire()
            route = io.plan_catch(target)
            if not route:
                raise PickupStopped('no catcher path at approach pose')
        io.follow_arm(route)
        io.start_suction()
        if not io.confirm_held():
            raise PickupStopped('hold unconfirmed')
        return target
    finally:
        io.stop_motion()
