"""Fixed-heading figure eight with internal common tangents. Offline planning only."""

import json
import math
from copy import deepcopy
from pathlib import Path

from path_planner import plan_from_dict


def crossed_eight(depth, radius, angle_deg=15):
    """Start at the frontmost point of the near circle, initially moving left."""
    separation = depth - 2 * radius
    if radius <= 0 or separation <= 2 * radius or not 1 <= angle_deg <= 30:
        raise ValueError("the two circles must be disjoint")
    phi = math.acos(2 * radius / separation)
    turn = math.pi - phi
    n = math.ceil(turn / math.radians(angle_deg))
    points = []

    def arc(cx, start, end, count):
        for i in range(count + 1):
            a = start + (end - start) * (i / count)
            points.append(
                {
                    "x_m": round(cx + radius * math.cos(a), 9),
                    "y_m": round(radius * math.sin(a), 9),
                    "yaw_deg": 0.0,
                }
            )

    arc(-radius, 0.0, turn, n)
    arc(-radius - separation, -phi, phi - 2 * math.pi, 2 * n)
    arc(-radius, -turn, 0.0, n)
    return points


def make_spec(base, speed, accel, lateral, rpm, depth=None, radius=None, angle_deg=15):
    spec = deepcopy(base)
    if depth is not None:
        spec["waypoints"] = crossed_eight(depth, radius, angle_deg)
        spec["route"] = "figure_eight_tangents"
        spec["constraints"]["default_corner_radius_m"] = radius
    spec["constraints"].update(
        v_max_mps=speed, a_acc_mps2=accel, a_dec_mps2=accel, a_lat_max_mps2=lateral, wheel_max_rpm=rpm
    )
    spec["follower"]["v_cap_mps"] = speed
    return spec


def plan(base, speed):
    if speed not in (1.7, 2.0):
        raise ValueError("unsupported speed")
    spec = make_spec(base.get("trajectory", base), speed, 0.95, 3.1, 600, 4.25, 0.8)
    traj = plan_from_dict(spec)
    bounds = traj.bounds()
    if (
        not 4.24 <= bounds["max_radius_m"] <= 4.25
        or bounds["max_abs_yaw_deg"] > 0.001
        or spec["follower"].get("mode") != "on"
        or spec["constraints"].get("corner_blend") != "g2"
        or not spec["follower"]["curve_slowdown"]
        or not math.isclose(bounds["peak_speed_mps"], speed)
        or spec["waypoints"][0] != spec["waypoints"][-1]
    ):
        raise ValueError("invalid closed figure eight")
    steps = [
        {"kind": "rest", "seconds": 3},
        {"kind": "trajectory", "seconds": math.ceil(traj.duration_s / 0.65 + 4)},
        {"kind": "rest", "seconds": 3},
    ]
    return {
        "route": "crossed-eight",
        "max_travel_m": 4.25,
        "max_yaw_deg": 10.0,
        "trajectory": spec,
        "steps": steps,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("route", type=Path)
    parser.add_argument("speed", type=float, choices=[1.7, 2.0])
    args = parser.parse_args()
    print(json.dumps(plan(json.loads(args.route.read_text()), args.speed), indent=2))
