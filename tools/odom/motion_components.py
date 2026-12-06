"""Separate planar motion from continuous F405 poses. Lengths in m, yaw in rad."""
import argparse
import json
import math
from pathlib import Path


def summarize(poses, initial_heading_error_deg=None):
    """Each pose is (x, y, yaw) at the odometry reference point, in one odom frame."""
    if len(poses) < 2:
        raise ValueError("At least two consecutive poses required")
    x0, y0, yaw0 = poses[0]
    heading = math.radians(initial_heading_error_deg or 0.)
    forward = left = dyaw_total = from_initial = from_turn = from_left = peak = 0.
    for (x, y, yaw), (nx, ny, nyaw) in zip(poses, poses[1:]):
        # SE(2) logarithm of the measured pose increment, constant body twist
        # within a sample. The midpoint rotation handles curved motion and reverse.
        turn = math.remainder(nyaw-yaw, math.tau)
        half = turn / 2
        sinc = math.sin(half)/half if half else 1.
        mid = yaw + half
        dx, dy = nx-x, ny-y
        u = (math.cos(mid)*dx + math.sin(mid)*dy) / sinc
        v = (-math.sin(mid)*dx + math.cos(mid)*dy) / sinc
        forward += u
        left += v
        dyaw_total += turn
        mid_course = heading + mid-yaw0
        initial = u * math.sin(heading)
        from_initial += initial
        from_turn += u*sinc*math.sin(mid_course) - initial
        from_left += v*sinc*math.cos(mid_course)
        peak = max(peak, abs(from_initial + from_turn + from_left))
    # Independent projection of the endpoint in the same reference frame.
    dx, dy = poses[-1][0]-x0, poses[-1][1]-y0
    ref = yaw0-heading
    return dict(body_forward_m=forward, body_left_m=left, turn_deg=math.degrees(dyaw_total),
                lateral_reference="initial_body" if initial_heading_error_deg is None else "course",
                initial_heading_error_deg=initial_heading_error_deg,
                initial_heading_contribution_m=from_initial if initial_heading_error_deg is not None else None,
                turning_contribution_m=from_turn, body_left_contribution_m=from_left,
                net_left_m=-math.sin(ref)*dx + math.cos(ref)*dy, peak_abs_left_m=peak)


def analyze_can(records, initial_heading_error_deg=None, start_us=None, end_us=None, *, allow_short_losses=False):
    segments = []
    poses = []
    previous = None
    generation = None
    first = None

    def finish():
        if len(poses) >= 2:
            segments.append(dict(start_us=first, end_us=previous["capture_us"], samples=len(poses),
                                 generation=generation, **summarize(poses, heading)))

    heading = initial_heading_error_deg
    for record in records:
        if record["id"] != "0x304":
            continue
        t = record["capture_us"]
        if (start_us is not None and t < start_us) or (end_us is not None and t > end_us):
            continue
        key = (record["boot"], record["frame_epoch"], record["config_revision"])
        v = record["value"]
        valid = (v["validity"] & 7) == 7
        if previous:
            step = (record["sequence"] - previous["sequence"]) % 2**32
            elapsed_us = t - previous["capture_us"]
            continuous = step == 1 and 0 < elapsed_us <= 50000
            if allow_short_losses and 2 <= step <= 6:
                continuous = 0 < elapsed_us <= 60000
        if previous and (not valid or key != generation or not continuous):
            finish()
            poses = []
            previous = None
            heading = None  # No course anchor for the newly started segment.
        if valid:
            if not poses:
                first, generation = t, key
            poses.append((v["x_mm"]/1000, v["y_mm"]/1000, math.radians(v["yaw_deg"])))
            previous = record
    finish()
    return segments


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("decoded_jsonl", type=Path)
    p.add_argument("--initial-heading-error-deg", type=float,
                   help="Measured initial forward yaw minus target course yaw; CCW positive")
    p.add_argument("--start-us", type=int)
    p.add_argument("--end-us", type=int)
    args = p.parse_args()
    with args.decoded_jsonl.open() as f:
        segments = analyze_can((json.loads(line) for line in f if line.strip()), args.initial_heading_error_deg,
                               args.start_us, args.end_us)
    print(json.dumps(segments, indent=2, allow_nan=False))
