"""Convert native planar scan bearings to the level laser frame before mount yaw."""


def level_scan(angle_min, increment, ranges, inverted=True):
    if inverted and len(ranges):
        return -(angle_min + (len(ranges) - 1) * increment), ranges[::-1]
    return angle_min, ranges
