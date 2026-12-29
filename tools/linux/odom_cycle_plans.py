"""Write single-leg mini PC plans and manifests for odometry trials that return to their start."""
import argparse
import json
import math
from pathlib import Path

import path_planner
from odom_linear_yaw import install
from trajectory_follower import TrajectoryFollower

RADIUS_M = 0.8
REPEATS = 3
WHEEL_CAP_RPM = 85.0
HOME_TOL_XY_MM = 30.0
HOME_TOL_YAW_DEG = 2.0


def pose(x, y, yaw=0.0):
    return dict(x_m=x, y_m=y, yaw_deg=yaw)


def compose(start, local):
    r = math.radians(start["yaw_deg"])
    a, b = math.cos(r), math.sin(r)
    x, y = local["x_m"], local["y_m"]
    return pose(start["x_m"] + a*x - b*y, start["y_m"] + b*x + a*y,
                start["yaw_deg"] + local["yaw_deg"])


def straight(name, x, y, role, *, staging=False):
    speed = .20 if staging else .28
    return leg(name, [pose(0.,0.),pose(x,y)], role, speed=speed,
               cmd_cap=.24 if staging else .30, arc=False)


def arc(name, side, forward):
    turn = 1 if side == "left" else -1
    points = []
    for i in range(31):
        theta = math.pi * i / 60
        points.append(pose(
            RADIUS_M * math.sin(theta) * (1 if forward else -1),
            turn * RADIUS_M * (1-math.cos(theta)),
            turn * math.degrees(theta) * (1 if forward else -1),
        ))
    return leg(name, points, "measurement" if forward else "return",
               speed=.14 if forward else .10, cmd_cap=.20 if forward else .14, arc=True)


def leg(name, points, role, *, speed, cmd_cap, arc):
    acc = (.30 if role == "measurement" else .20) if arc else (.35 if role == "measurement" else .25)
    follower = dict(
        mode="on", v_cap_mps=cmd_cap, lead_time_s=.055, kv_accel_ff_s=.015,
        speed_gain_schedule=True, max_pos_err_m=.15, kp_xy=2., kp_yaw=2.5,
        damping_ratio=.75, end_speed_tol_mps=.05,
    )
    trajectory = dict(
        route=name,
        waypoints=points,
        ds_m=.005 if arc else .01,
        constraints=dict(
            v_max_mps=speed, a_acc_mps2=acc, a_dec_mps2=acc, a_lat_max_mps2=3.2,
            omega_max_rad_s=(.36 if role == "measurement" else .26) if arc else 1.5,
            default_corner_radius_m=RADIUS_M, corner_blend="g2",
            wheel_max_rpm=WHEEL_CAP_RPM, steer_max_dps=360.,
        ),
        follower=follower,
    )
    if arc:
        trajectory["yaw_profile"] = "linear_arc_length"
        follower["omega_cap_rad_s"] = .42 if role == "measurement" else .28
    traj = path_planner.plan_from_dict(trajectory)
    TrajectoryFollower(traj, config=follower)
    b = traj.bounds()
    assert b["peak_speed_mps"] <= speed + 1e-9
    rows = [traj.sample(traj.duration_s * i/1000) for i in range(1001)]
    if arc:
        side = math.copysign(1., points[-1]["y_m"])
        radial_error = max(abs(math.hypot(r.x_m, r.y_m - side*RADIUS_M) - RADIUS_M) for r in rows)
        assert radial_error < .001
        rates = [r.omega_rad_s/r.speed_mps for r in rows if r.speed_mps > .01]
        assert max(rates)-min(rates) < 1e-9
    else:
        radial_error = None
    return dict(
        max_travel_m=round(math.ceil((b["max_radius_m"]-1e-10)*1000)/1000, 3),
        max_yaw_deg=96.0 if arc else 10.0,
        trajectory=trajectory,
        steps=[dict(kind="rest", seconds=3.),
               dict(kind="trajectory", seconds=max(15., math.ceil(traj.duration_s+4.))),
               dict(kind="rest", seconds=3.)],
    ), rows, radial_error


def generate(out):
    install()
    straight_plans = [
        straight("reverse-150", -1.5, 0., "measurement"),
        straight("forward-150", 1.5, 0., "measurement"),
        straight("lateral-stage", -1., 0., "transit", staging=True),
        straight("left-100", 0., 1., "measurement"),
        straight("right-100", 0., -1., "measurement"),
        straight("lateral-home", 1., 0., "home", staging=True),
        straight("arc-stage", -1.7, 0., "transit", staging=True),
        straight("arc-home", 1.7, 0., "home", staging=True),
    ]
    plans = {plan["trajectory"]["route"]: (plan, rows, radial) for plan, rows, radial in (
        straight_plans + [arc(f"{side}-arc-{kind}", side, kind == "out")
                          for side in ("left","right") for kind in ("out","back")]
    )}
    circuits = [
        ("longitudinal", [("reverse-150","measurement"),("forward-150","measurement")]),
        ("lateral", [("lateral-stage","transit"),("left-100","measurement"),
                     ("right-100","measurement"),("lateral-home","home")]),
        *[(f"{side}-arc", [("arc-stage","transit"),(f"{side}-arc-out","measurement"),
                           (f"{side}-arc-back","return"),("arc-home","home")])
          for side in ("left","right")],
    ]
    meta = dict(
        coordinate_frame="trial_start_body_x_forward_y_left_yaw_ccw",
        start_pose=pose(0.,0.),
        repeats_per_circuit=REPEATS,
        test_split=["fit", "fit", "holdout"],
        wheel_cap_rpm=WHEEL_CAP_RPM,
        proposed_home_tolerance={"xy_mm": HOME_TOL_XY_MM, "yaw_deg": HOME_TOL_YAW_DEG},
        start_each_leg="local_options_after_ready",
        schedule=[
            dict(trial_id=f"{name}-{repeat:02d}", circuit=name,
                 use="holdout" if repeat == REPEATS else "fit")
            for repeat in range(1, REPEATS+1)
            for name in ("left-arc", "right-arc", "longitudinal", "lateral")
        ],
        circuits=[],
    )
    for name, phases in circuits:
        anchor = pose(0.,0.)
        record = dict(id=name, legs=[])
        for leg_name, role in phases:
            plan, rows, radial = plans[leg_name]
            begin = anchor
            final = rows[-1]
            anchor = compose(anchor, pose(final.x_m,final.y_m,final.yaw_deg))
            record["legs"].append(dict(
                id=leg_name, role=role, plan=f"legs/{leg_name}.json",
                log_dir=f"{len(record['legs'])+1:02d}-{leg_name}",
                start=begin, end=anchor,
                path=[compose(begin, pose(r.x_m,r.y_m,r.yaw_deg)) for r in rows[::20]],
                peak_speed_mps=max(r.speed_mps for r in rows),
                planned_duration_s=final.t_s,
                max_radius_deviation_mm=None if radial is None else radial*1000,
            ))
        assert math.hypot(anchor["x_m"],anchor["y_m"]) < 1e-8
        assert abs(anchor["yaw_deg"]) < 1e-8
        meta["circuits"].append(record)
    out.mkdir(parents=True, exist_ok=True)
    (out/"legs").mkdir(exist_ok=True)
    for name, (plan, _, _) in plans.items():
        (out/"legs"/f"{name}.json").write_text(json.dumps(plan, indent=2)+"\n")
    (out/"circuits.json").write_text(json.dumps(meta, indent=2)+"\n")
    print(f"{len(meta['circuits'])} closed routes, {len(plans)} native leg plans in {out}")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    generate(parser.parse_args().out)
