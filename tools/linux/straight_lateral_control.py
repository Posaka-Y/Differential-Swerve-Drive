"""Lateral steering for translation along a line fixed at departure."""


def lateral_steer_offset_deg(cross_track_m, gain_deg_per_m, limit_deg=6.0):
    """Return the steering offset toward the line in the travel frame."""
    return max(-limit_deg, min(limit_deg, -gain_deg_per_m * cross_track_m))
