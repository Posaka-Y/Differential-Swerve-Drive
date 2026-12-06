"""Offline shape and speed planning. Pose units are metres and CAD yaw degrees."""

import argparse
import json
from pathlib import Path

import numpy as np
from drive import DRIVE_RATIO, RPM_PER_RAD_S, STEER_RATIO
from scipy.interpolate import CubicHermiteSpline
from scipy.optimize import minimize_scalar

# Pivot coordinates measured in the opening plan's CAD base frame, from the
# lowered-LiDAR USD revolutes and tread cylinders (opening-drive comparison).
PIVOTS = np.array(
    [[-0.23380231, -0.13498597], [0.23380261, -0.13498547], [0.00000064, 0.26997150]]
)
RADII = np.array([0.034, 0.034, 0.034])


def rotate_left(x):
    return np.stack((-x[..., 1], x[..., 0]), axis=-1)


def body_frame(x, yaw):
    c, s = np.cos(yaw), np.sin(yaw)
    return np.stack((c * x[:, 0] + s * x[:, 1], -s * x[:, 0] + c * x[:, 1]), axis=-1)


def wheel_vectors(curve, u):
    pose, first, second = (curve(u, k) for k in range(3))
    translation = body_frame(first[:, :2], pose[:, 2])
    derivative = body_frame(second[:, :2], pose[:, 2]) - first[
        :, 2, None
    ] * rotate_left(translation)
    arm = rotate_left(PIVOTS)
    return (
        translation[:, None] + first[:, 2, None, None] * arm,
        derivative[:, None] + second[:, 2, None, None] * arm,
    )


def pose_curve(path, tension):
    poses = np.asarray(path, dtype=float).copy()
    if (
        poses.ndim != 2
        or poses.shape[1] != 3
        or not len(poses)
        or not np.isfinite(poses).all()
    ):
        raise ValueError("Expected finite (x_m, y_m, yaw_deg) rows")
    poses[:, 2] = np.unwrap(np.deg2rad(poses[:, 2]))
    metric = np.array([1.0, 1.0, 0.27])
    poses = poses[
        np.r_[True, np.linalg.norm(np.diff(poses, axis=0) * metric, axis=1) > 1e-10]
    ]
    if len(poses) == 1:
        return None
    du = np.linalg.norm(np.diff(poses, axis=0) * metric, axis=1)
    chord = np.diff(poses, axis=0) / du[:, None]
    # Local blending keeps every mandatory waypoint; C1 through each knot.
    tangent = np.vstack((chord[0], tension * (chord[1:] + chord[:-1]) / 2, chord[-1]))
    return CubicHermiteSpline(np.r_[0.0, np.cumsum(du)], poses, tangent)


def profile(curve, motor_limit, uniform=False):
    # Split at every cubic knot. Acceleration is affine on each cell, hence
    # its norm is bounded by the larger endpoint norm (one-sided at knots).
    cells = [
        np.linspace(a, b, max(4, int(np.ceil((b - a) / 0.008))) + 1)[:-1]
        for a, b in zip(curve.x, curve.x[1:])
    ]
    u = np.r_[np.concatenate(cells), curve.x[-1]]
    h = np.diff(u)
    mid = u[:-1] + h / 2
    first = curve(mid, 1)
    second = curve(mid, 2)
    variation = curve(mid, 3) * h[:, None] / 2
    left, right = second - variation, second + variation
    acc = np.maximum(
        np.linalg.norm(left[:, :2], axis=1), np.linalg.norm(right[:, :2], axis=1)
    )
    yaw_acc = np.maximum(abs(left[:, 2]), abs(right[:, 2]))
    speed = np.linalg.norm(first[:, :2], axis=1) + h * acc / 2
    yaw_rate = abs(first[:, 2]) + h * yaw_acc / 2
    wheel, dw = wheel_vectors(curve, mid)
    norm = np.linalg.norm(wheel, axis=2)
    deriv = (acc + yaw_rate * speed)[:, None] + yaw_acc[:, None] * np.linalg.norm(
        PIVOTS, axis=1
    )
    low = norm - h[:, None] * deriv / 2
    if np.any(low <= 1e-10):
        raise ValueError(
            "Unresolved zero wheel velocity; split at a stop and pre-steer"
        )
    high = norm + h[:, None] * deriv / 2
    # d cross(w,w')/du = cross(w,w''). Unlike |w'|/|w|, this
    # bound accounts for wheel acceleration parallel to the rolling axis.
    jerk = curve(mid, 3)
    ddw = (
        np.linalg.norm(jerk[:, :2], axis=1)
        + 2 * yaw_rate * acc
        + (yaw_acc + yaw_rate**2) * speed
    )[:, None] + abs(jerk[:, 2, None]) * np.linalg.norm(PIVOTS, axis=1)
    cross = abs(wheel[:, :, 0] * dw[:, :, 1] - wheel[:, :, 1] * dw[:, :, 0])
    steer = np.minimum(deriv / low, (cross + h[:, None] * high * ddw / 2) / low**2)
    motor = RPM_PER_RAD_S * (high / (RADII * DRIVE_RATIO) + steer / STEER_RATIO)
    cap = motor_limit / motor.max(axis=1)
    # Conservative comparison assumptions: 1 m/s² translational, 3 rad/s² yaw.
    # Half of each goes to curvature and half to path acceleration.
    cap = np.minimum(cap, np.sqrt(0.5 / np.maximum(acc, 1e-12)))
    cap = np.minimum(cap, np.sqrt(1.5 / np.maximum(yaw_acc, 1e-12)))
    accel = np.minimum(
        0.5 / np.maximum(speed, 1e-12), 1.5 / np.maximum(yaw_rate, 1e-12)
    )
    if uniform:
        cap[:] = min(cap)
        accel[:] = min(accel)
    b = np.r_[0.0, np.minimum(cap[:-1], cap[1:]) ** 2, 0.0]
    for i, step in enumerate(2 * h * accel):
        b[i + 1] = min(b[i + 1], b[i] + step)
    for i in range(len(h) - 1, -1, -1):
        b[i] = min(b[i], b[i + 1] + 2 * h[i] * accel[i])
    v = np.sqrt(b)
    t = np.r_[0.0, np.cumsum(2 * h / (v[:-1] + v[1:]))]
    bound = (motor * np.maximum(v[:-1], v[1:])[:, None]).max()
    return u, v, t, float(bound)


def solve(path, limit, *, optimize_shape=True):
    if not np.isfinite(limit) or limit <= 0:
        raise ValueError("Motor output speed limit must be positive")
    fixed = pose_curve(path, 1.0)
    if fixed is None:
        return {"hold_pose": path[0], "duration_s": 0.0}

    def duration(tension):
        try:
            return profile(pose_curve(path, tension), limit)[2][-1]
        except ValueError:
            return np.inf

    # Bounded scalar nonlinear optimization with the fixed seed retained.
    shape = 1.0
    if optimize_shape:
        opt = minimize_scalar(
            duration, bounds=(0.45, 1.55), method="bounded", options={"xatol": 0.0005}
        )
        shape = min((1.0, 0.45, 1.55, opt.x), key=duration)
    curve = pose_curve(path, shape)
    u, v, t, bound = profile(curve, limit)
    # Dense trajectory for independent consumers. Exact interpolation is via
    # saved cubic coefficients, with constant u acceleration per time cell.
    stamps = np.linspace(0.0, t[-1], max(3, int(np.ceil(t[-1] / 0.005)) + 1))
    i = np.minimum(np.searchsorted(t, stamps, side="right") - 1, len(t) - 2)
    dt = stamps - t[i]
    a = np.diff(v) / np.diff(t)
    s = u[i] + v[i] * dt + 0.5 * a[i] * dt**2
    vel = v[i] + a[i] * dt
    w, dw = wheel_vectors(curve, s)
    length = np.linalg.norm(w, axis=2)
    drive = length * vel[:, None] * RPM_PER_RAD_S / RADII
    steer = (
        (w[:, :, 0] * dw[:, :, 1] - w[:, :, 1] * dw[:, :, 0])
        / length**2
        * vel[:, None]
        * RPM_PER_RAD_S
    )
    m1, m2 = (
        drive / DRIVE_RATIO + steer / STEER_RATIO,
        -drive / DRIVE_RATIO + steer / STEER_RATIO,
    )
    peak = float(np.max(np.abs([m1, m2])))
    if not peak <= bound + 1e-6 or bound > limit + 1e-6:
        raise RuntimeError("Continuous bound or sampled motor speed check failed")
    return {
        "duration_s": t[-1],
        "uniform_s": profile(fixed, limit, True)[2][-1],
        "fixed_shape_s": profile(fixed, limit)[2][-1],
        "tension": shape,
        "bound_rpm": bound,
        "sampled_peak_rpm": peak,
        "knots": curve.x.tolist(),
        "pose_coefficients_xy_rad": curve.c.tolist(),
        "u": u.tolist(),
        "u_dot": v.tolist(),
        "t_s": t.tolist(),
        "sample_t_s": stamps.tolist(),
        "pose_xy_rad": curve(s).tolist(),
        "steering_rad": np.unwrap(np.arctan2(w[:, :, 1], w[:, :, 0]), axis=0).tolist(),
        "wheel_rpm": drive.tolist(),
        "steer_rpm": steer.tolist(),
    }


def align_modules(result, previous, limit):
    """At rest choose the nearest equivalent rolling direction for each wheel."""
    if "hold_pose" in result:
        return previous
    angles = np.asarray(result["steering_rad"])
    flips = np.rint((previous - angles[0]) / np.pi).astype(int)
    angles += np.pi * flips
    result["steering_rad"] = angles.tolist()
    result["wheel_rpm"] = (
        np.asarray(result["wheel_rpm"]) * np.where(flips % 2, -1, 1)
    ).tolist()
    delta = angles[0] - previous
    # Rest-to-rest cubic smoothstep has maximum normalized slope 1.5.
    # 40 steer rpm is a provisional independent cap on stationary alignment.
    steer_limit = min(40.0, limit * STEER_RATIO)
    result["presteer"] = {
        "start_rad": previous.tolist(),
        "end_rad": angles[0].tolist(),
        "duration_s": float(1.5 * max(abs(delta)) * RPM_PER_RAD_S / steer_limit),
        "interpolation": "3*f^2-2*f^3",
        "wheel_rpm": 0.0,
    }
    return angles[-1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--plan",
        type=Path,
        default=Path(__file__).with_name("opening_four_ball_plan.json"),
    )
    parser.add_argument("--motor-rpm", type=float, default=469 * 0.9)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--initial-steer-deg", type=float, nargs=3, default=[-90.0] * 3)
    parser.add_argument(
        "--trace",
        type=Path,
        help="Recorded opening field state for CAD clearance validation",
    )
    parser.add_argument(
        "--library", type=Path, help="Host upper-arm library for CAD validation"
    )
    args = parser.parse_args()
    if bool(args.trace) != bool(args.library):
        parser.error("--trace and --library must be supplied together")
    accepts = None
    if args.trace:
        from diamond_clearance import layout_check

        accepts = layout_check(args.trace, args.library)
    previous = np.radians(args.initial_steer_deg)
    if not np.isfinite(previous).all():
        parser.error("initial steering angles must be finite")
    legs = []
    for action in json.loads(args.plan.read_text())["route"]:
        for loaded, leg in enumerate(action["legs"]):
            result = solve(leg["path"], args.motor_rpm)
            previous = align_modules(result, previous, args.motor_rpm)
            candidate = dict(ball=action["ball"], loaded=bool(loaded), **result)
            if accepts and not accepts(candidate):
                raise ValueError(
                    f"Obstructed route for {action['ball']}, loaded={bool(loaded)}"
                )
            legs.append(candidate)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(
            {
                "motor_limit_rpm": args.motor_rpm,
                "static_layout_checked": bool(accepts),
                "legs": legs,
            },
            allow_nan=False,
        )
    )
