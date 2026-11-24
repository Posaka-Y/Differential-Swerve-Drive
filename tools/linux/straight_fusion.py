"""Replay F405 predictions and associated LiDAR features in start-body axes."""
import math
from itertools import groupby
from operator import itemgetter

from swerve_localization.core import CourseFilter, OdomSample, wrap

WALL_DISTANCE_SIGMA_M = .012
FRONT_SIGMA_M = .015
WALL_ANCHOR_RADIUS_M = .10
WALL_PLANE_LIMIT_RAD = math.radians(1)
FRONT_LIMIT_M = .10


def fuse_scan(core, wall, wall_normal, scan, profile, mount, odom_pose):
    """Fuse a local wall distance and a matched front profile."""
    accepted = set()
    odom_x, odom_y, odom_yaw = odom_pose
    if (wall is not None and wall_normal is not None
            and math.hypot(odom_x, odom_y) <= WALL_ANCHOR_RADIUS_M):
        _, distance_mm, yaw_deg = wall
        nx, ny = math.cos(wall_normal), math.sin(wall_normal)
        observed_yaw = math.radians(yaw_deg)
        # A normal that rotates much more than the F405 indicates a changing
        # surface or fit interval. Test against ODOM to keep the gate independent.
        disagreement = abs(wrap(observed_yaw - odom_yaw))
        if disagreement <= WALL_PLANE_LIMIT_RAD:
            residual = -distance_mm / 1000 - (nx * core.pose[0] + ny * core.pose[1])
            if core.measure([[nx, ny, 0]], [residual], [[WALL_DISTANCE_SIGMA_M**2]],
                            adjust=(False, True, False)):
                accepted.add('right_wall_normal')
    if scan is not None and profile is not None:
        geometry, encoded = scan
        ranges = geometry.decode(encoded) if geometry is not None else None
        if ranges is not None:
            # A small yaw bias moves distant returns between transverse bands.
            # Use the F405 gyro-fused yaw for matching this session profile.
            lateral, yaw = 1000 * core.pose[1], math.degrees(odom_yaw)
            match = profile.match(ranges, geometry.bearings, (None, lateral, yaw), mount, geometry.range)
            if match is not None:
                residual = match[0] / 1000 - core.pose[0]
                if abs(residual) <= FRONT_LIMIT_M and core.measure([[1, 0, 0]], [residual],
                                                                  [[FRONT_SIGMA_M**2]],
                                                                  adjust=(True, False, False)):
                    accepted.add('front_x')
    return accepted


def replay(odom, observations, *, start, end, gap, generation, wall_normal, profile, mount):
    """Yield (host stamp, pose in mm/mm/deg, accepted feature names).

    ODOM and observation inputs are time-sorted. A short recorded gap uses the
    next valid endpoint in the same generation. A longer or invalid gap ends
    the estimate until a new declared origin.
    """
    core = CourseFilter((), (0, 0, 0))
    scans = iter(sorted(observations.items()))
    pending = next(scans, None)
    for stamp, group in groupby(odom, key=itemgetter(0)):
        if stamp < start:
            continue
        if stamp > end:
            break
        # USB can deliver several F405 frames with the same host time. Treat
        # them as one endpoint, without hiding invalidity inside the batch.
        poses = [pose for _, pose in group]
        if (None in poses or generation is None
                or stamp - (start if core.pose is None else core.raw_odom.stamp) > gap):
            yield stamp, None, None
            break
        x, y, yaw = poses[-1]
        sample = OdomSample(stamp, (x / 1000, y / 1000, math.radians(yaw)), generation)
        if core.pose is None:
            core.initialize(sample, sample.pose)
        prev = core.raw_odom
        accepted_at_odom = None
        while pending is not None and pending[0] <= stamp:
            t, (wall, scan) = pending
            pending = next(scans, None)
            if t < prev.stamp or t < core.stamp:
                continue
            fraction = (t - prev.stamp) / (stamp - prev.stamp) if stamp > prev.stamp else 0
            delta = [b - a for a, b in zip(prev.pose, sample.pose)]
            delta[2] = wrap(delta[2])
            at_scan = tuple(a + fraction * d for a, d in zip(prev.pose, delta))
            core.advance(OdomSample(t, at_scan, generation))
            accepted = fuse_scan(core, wall, wall_normal, scan, profile, mount, at_scan)
            if t == stamp:
                accepted_at_odom = accepted
            else:
                yield t, output_pose(core), accepted
        if stamp > prev.stamp:
            core.predict(sample, max_gap=gap)
        yield stamp, output_pose(core), accepted_at_odom


def output_pose(core):
    return (float(1000 * core.pose[0]), float(1000 * core.pose[1]), math.degrees(core.pose[2]))
