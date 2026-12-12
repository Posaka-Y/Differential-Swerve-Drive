"""Hold out real figure-eight plans and sustained cruise from the Optuna search."""

import json
import math
import sys
import time
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import mean, median
from types import SimpleNamespace

import curve_log_match as field
from night_resources import save

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools/linux"))
import path_planner
from trajectory_follower import TrajectoryFollower, TrajectoryStop

ROUTE = HERE / "curve_validation_route.json"
FRICTIONS = (0.25, 0.30, 0.35, 0.40, 0.45, 0.65)
ROUTES = ("eight_2.6", "eight_2.8", "eight_3.2", "straight_900")
ARMS = {
    "current": {},
    "176": dict(
        lead_time_s=0.075,
        kv_accel_ff_s=0.055,
        kp_xy=5.0,
        kp_yaw=4.8,
        damping_ratio=0.50,
        speed_gain_schedule=True,
        speed_schedule_ref_mps=3.06,
    ),
    "177": dict(
        lead_time_s=0.080,
        kv_accel_ff_s=0.050,
        kp_xy=5.0,
        kp_yaw=4.2,
        damping_ratio=0.55,
        speed_gain_schedule=True,
        speed_schedule_ref_mps=3.06,
    ),
}
PERIOD = 0.020
REST_S = 1.5
STEP_LIMIT_S = 34.97
PROFILE_YAW_DEG = 10.0
PROFILE_MOVE_M = 3.4 + 0.1
# The grounded mini PC profile uses its own wheel conversion for the speed guard.
PROFILE_SPEED_MPS = 3.0 * 500.0 / 60 * math.tau * 0.0325
WHEEL_RADIUS = 0.034  # grounded USD and C++ module geometry, not the generic planner default
CRUISE = math.tau * WHEEL_RADIUS * 900 / 60
MODEL = HERE / "curve_validation_model.json"


def check_model(stage, usd, cases):
    """Pin the original curve rig, including referenced USD layers and runtime contact geometry."""
    from pxr import Usd, UsdPhysics

    folder = usd.resolve().parent
    layers = {}
    for layer in stage.GetUsedLayers():
        if layer.realPath:
            source = Path(layer.realPath).resolve()
            if source.is_relative_to(folder):
                layers[source.relative_to(folder).as_posix()] = sha256(source.read_bytes()).hexdigest()
    if layers != json.loads(MODEL.read_text())["usd_sha256"]:
        raise ValueError("Curve rig differs from the recorded USD layers. Do not pool model revisions.")
    for case in cases:
        root = stage.GetPrimAtPath(f"/World/envs/env_{case['environment']:05d}/Robot")
        treads = [p for p in Usd.PrimRange(root) if p.HasAPI(UsdPhysics.CollisionAPI)
                  and p.GetAttribute("physics:collisionEnabled").Get()]
        types = Counter((p.GetTypeName(), p.GetAttribute("physics:approximation").Get()) for p in treads)
        if (types != {("Cylinder", None): 3, ("Mesh", "convexHull"): 3}
                or any(p.GetName() != "tread_collision" for p in treads)
                or any((p.GetAttribute("radius").Get(), p.GetAttribute("height").Get()) != (WHEEL_RADIUS, .024)
                       for p in treads if p.GetTypeName() == "Cylinder")):
            raise ValueError(f"Unexpected wheel contacts in {root.GetPath()}: {types}")
    return layers


def build_cases():
    return [
        dict(environment=i, friction=mu, torque_scale=1.0, distance_m=19.0, slot=i % len(ROUTES))
        for i, mu in enumerate(mu for mu in FRICTIONS for _ in ROUTES)
    ]


def route_for(case, repeat):
    return ROUTES[(case["slot"] + repeat) % len(ROUTES)]


def plan_spec(route):
    spec = json.loads(ROUTE.read_text())
    if route == "straight_900":
        spec["waypoints"] = [spec["waypoints"][0], dict(x_m=-18.0, y_m=0.0, yaw_deg=0.0)]
        spec["constraints"].update(v_max_mps=CRUISE, a_acc_mps2=1.5, a_dec_mps2=1.5, wheel_max_rpm=1050.0)
        spec["follower"]["v_cap_mps"] = CRUISE
    else:
        spec["constraints"]["a_lat_max_mps2"] = float(route.split("_")[1])
    spec["route"] = route
    return spec


def make_follower(route, trajectory, arm):
    return TrajectoryFollower(trajectory, {**plan_spec(route)["follower"], **ARMS[arm]})


def f405_pose(row):
    return SimpleNamespace(x_mm=float(row[0]), y_mm=float(row[1]), yaw_deg=math.degrees(row[2]), validity=3)


def profile_stop(pose, speed):
    """Grounded figure-eight limits, relative to F405 initialization before the first rest."""
    if not all(math.isfinite(v) for v in (*pose, speed)):
        return "invalid_pose"
    if math.hypot(pose[0], pose[1]) > PROFILE_MOVE_M * 1000:
        return "profile_travel"
    if abs(math.remainder(math.degrees(pose[2]), 360)) > PROFILE_YAW_DEG:
        return "profile_yaw"
    if speed > PROFILE_SPEED_MPS:
        return "profile_speed"
    return ""


def check_profiles(cases, odometry, failed, reasons):
    speeds = odometry.speeds_mps()
    for i, case in enumerate(cases):
        if not failed[i] and case["preset"].startswith("eight_"):
            reason = profile_stop(odometry.pose[i], speeds[i])
            if reason:
                failed[i] = True
                reasons[i] = reason
    return speeds


def cross_track(path, s, x, y):
    # Project only onto the local branch at the figure-eight crossing.
    lo, hi = max(0.0, s - 0.45), min(path.total_length_m, s + 0.45)
    for _ in range(3):
        px, py, tx, ty, _ = path.eval(s)
        s = max(lo, min(hi, s + tx * (x - px) + ty * (y - py)))
    px, py, tx, ty, _ = path.eval(s)
    return 1000 * (tx * (y - py) - ty * (x - px))


def wheel_distances(trace, counts):
    """Diagnostic only. Compare simulated encoder travel with no-slip kinematics from odometry.c."""
    forward = left = turn = 0.
    for prev, now in zip(trace, trace[1:]):
        da = math.radians(math.remainder(now[4] - prev[4], 360))
        a = math.radians(prev[4]) + da / 2
        dx, dy = 1000 * (now[2] - prev[2]), 1000 * (now[3] - prev[3])
        forward += dx * math.cos(a) + dy * math.sin(a)
        left += dy * math.cos(a) - dx * math.sin(a)
        turn += da
    expected = [left + 200 * turn, forward + 80 * turn, forward - 80 * turn]
    measured = [-counts[0], -counts[1], counts[2]]
    return dict(expected=[round(v, 2) for v in expected],
                measured=[round(float(n) * math.pi * 58 / 8192, 2) for n in measured])


def measure(
    cases,
    followers,
    odometry,
    step,
    view,
    origins,
    start_xyz,
    forward,
    left,
    start_yaw,
    failed,
    reasons,
    peak,
    peak_tick,
    peak_axis,
    substeps,
    feedback,
    recording=None,
):
    """Sample state at the same instant as follower.update, before issuing the next command."""
    import numpy as np

    count = len(cases)
    target = np.zeros((count, 3), dtype=np.float32)
    rows = [dict(lane=c["environment"], route=c["preset"], friction=c["friction"], trace=[]) for c in cases]
    finished = np.zeros(count, dtype=bool)
    links = []
    post_frames = round(REST_S / PERIOD)
    start_counts = odometry.counts.copy()
    for i, f in enumerate(followers):
        f.start(f405_pose(odometry.pose[i]))
    for frame in range(math.ceil(STEP_LIMIT_S / PERIOD) + 1 + post_frames):
        t = frame * PERIOD
        target.fill(0.0)
        if recording is not None:
            links.append(view.get_link_transforms().cpu().numpy().copy())
        speeds = check_profiles(cases, odometry, failed, reasons)
        pose = view.get_root_transforms().cpu().numpy().astype(float)
        xyz = pose[:, :3] - origins
        disp = xyz[:, :2] - start_xyz[:, :2]
        true_x = np.sum(disp * forward, axis=1)
        true_y = np.sum(disp * left, axis=1)
        qx, qy, qz, qw = pose[:, 3:].T
        yaw = np.rad2deg(np.arctan2(2 * (qw * qz + qx * qy), 1 - 2 * (qy * qy + qz * qz))) - start_yaw
        for i, f in enumerate(followers):
            row = rows[i]
            if finished[i]:
                if (frame == round(row["elapsed_s"] / PERIOD) + post_frames
                        and np.isfinite(pose[i]).all()):
                    row["rest_truth_mm"] = [round(float(v) * 1000, 3) for v in (true_x[i], true_y[i])]
                if not row["failed"] and failed[i] and t <= row["elapsed_s"] + REST_S:
                    row.update(failed=True, reason=reasons[i], rest_stop_s=round(t, 3))
                continue
            if not failed[i] and (
                not np.isfinite(pose[i]).all()
                or not 0 < xyz[i, 2] < 0.30
                or qx[i] ** 2 + qy[i] ** 2 > 0.1
                or not np.isfinite(odometry.pose[i]).all()
            ):
                reasons[i] = "invalid_pose"
                failed[i] = True
            if not failed[i] and t >= STEP_LIMIT_S:
                failed[i] = True
                reasons[i] = "horizon_timeout"
            if not failed[i]:
                estimate = f405_pose(odometry.pose[i])
                try:
                    vx, vy, omega = f.update(t, estimate)
                except TrajectoryStop as error:
                    failed[i] = True
                    reasons[i] = str(error)
                else:
                    target[i] = vy, -vx, omega
                    if f.done and (
                        f._in_tol_since_s is None or t - f._in_tol_since_s < f.cfg["end_settle_s"]
                    ):
                        failed[i] = True
                        reasons[i] = "settle_timeout"
            if np.isfinite(pose[i]).all() and np.isfinite(odometry.pose[i]).all():
                x, y = float(true_x[i]), float(true_y[i])
                ex, ey, eyaw = f._local(f405_pose(odometry.pose[i]))
                ref = f.trajectory.sample(f._phase_s)
                trace = row["trace"]
                speed = math.hypot(x - trace[-1][2], y - trace[-1][3]) / PERIOD if trace else 0.0
                trace.append(
                    [
                        round(t, 3),
                        round(f._phase_s, 5),
                        x,
                        y,
                        float(yaw[i]),
                        ex,
                        ey,
                        eyaw,
                        1000 * math.hypot(x - ref.x_m, y - ref.y_m),
                        cross_track(f.trajectory.path, ref.s_m, x, y),
                        abs(math.remainder(yaw[i] - ref.yaw_deg, 360)),
                        1000 * math.hypot(x - ex, y - ey),
                        f._speed_scale,
                        speed,
                        ref.speed_mps,
                        *feedback[i, :, 2].astype(float).tolist(),
                        *feedback[i, :, 0].astype(float).tolist(),
                        *target[i].astype(float).tolist(),
                        float(speeds[i]),
                        math.degrees(odometry.pose[i, 2]),
                    ]
                )
            if failed[i] or f.done:
                finished[i] = True
                target[i] = 0.0
                row.update(
                    failed=bool(failed[i]),
                    reason=reasons[i],
                    elapsed_s=round(t, 3),
                    peak_wheel_rpm=round(float(peak[i]), 2),
                    peak_wheel_time_s=round(float(peak_tick[i]) * 0.001, 3),
                    peak_wheel_id=int(peak_axis[i]) + 1,
                )
                finish(row, f.trajectory)
                if row["trace"]:
                    row["j4_j5_j6_mm"] = wheel_distances(row["trace"], odometry.counts[i] - start_counts[i])
        if finished.all() and frame >= max(round(r["elapsed_s"] / PERIOD) for r in rows) + post_frames:
            if recording is not None:
                recording.parent.mkdir(parents=True, exist_ok=True)
                np.savez_compressed(recording, poses=np.stack(links), names=view.shared_metatype.link_names,
                                    origins=origins, lanes=[r["lane"] for r in rows], dt=PERIOD)
            return rows
        for _ in range(substeps):
            step(target)
    raise RuntimeError("unaccounted validation lane")


TRACE = "t_s phase_s x_m y_m yaw_deg odom_x_m odom_y_m odom_yaw_deg xy_mm cross_mm yaw_err_deg odom_err_mm speed_scale speed_mps planned_mps wheel1_rpm wheel2_rpm wheel3_rpm steer1_deg steer2_deg steer3_deg cad_vx_cmd cad_vy_cmd omega_cmd f405_speed_mps profile_yaw_deg".split()


def finish(row, trajectory):
    samples = row["trace"]
    if not samples:
        return
    moving = [s for s in samples if s[1] < trajectory.duration_s - 1e-5] or samples
    end = trajectory.sample(trajectory.duration_s)
    longest = current = wheel_streak = wheel_longest = 0
    for s in samples:
        current = current + 1 if s[14] >= CRUISE * 0.99 and abs(s[13] / CRUISE - 1) <= 0.05 else 0
        longest = max(current, longest)
        on_target = s[14] >= CRUISE * 0.99 and all(855 <= abs(v) <= 945 for v in s[15:18])
        wheel_streak = wheel_streak + 1 if on_target else 0
        wheel_longest = max(wheel_longest, wheel_streak)
    row.update(
        xy_rms_mm=round(math.sqrt(mean(s[8] ** 2 for s in moving)), 3),
        cross_rms_mm=round(math.sqrt(mean(s[9] ** 2 for s in moving)), 3),
        cross_peak_mm=round(max(abs(s[9]) for s in moving), 3),
        yaw_peak_deg=round(max(s[10] for s in samples), 3),
        odom_peak_mm=round(max(s[11] for s in samples), 3),
        min_scale=round(min(s[12] for s in samples), 4),
        end_mm=round(1000 * math.hypot(end.x_m - samples[-1][2], end.y_m - samples[-1][3]), 3),
        progress_pct=round(100 * trajectory.sample(samples[-1][1]).s_m / trajectory.path.total_length_m, 2),
        cruise_s=round(PERIOD * longest, 3),
        wheel_cruise_s=round(PERIOD * wheel_longest, 3),
    )
    if "position error" in row.get("reason", "") or "yaw error" in row.get("reason", ""):
        row["guard"] = guard_metrics(samples[-1], trajectory)
    prefix = [s for s in samples if s[0] <= 2.0]
    if prefix[-1][0] == 2.0:
        row["first2_cross_rms_mm"] = round(math.sqrt(mean(s[9] ** 2 for s in prefix)), 3)


def guard_metrics(sample, trajectory):
    """Positive lag means the chassis is behind the slowed reference."""
    s = dict(zip(TRACE, sample, strict=True))
    ref = trajectory.sample(s["phase_s"])
    dx, dy = ref.x_m - s["x_m"], ref.y_m - s["y_m"]
    return {
        "s_m": round(ref.s_m, 4),
        "curvature_per_m": round(ref.curvature, 4),
        "lag_mm": round(1000 * (ref.tx * dx + ref.ty * dy), 2),
        "cross_mm": round(abs(s["cross_mm"]), 2),
        "odom_mm": round(s["odom_err_mm"], 2),
        "speed_mps": round(s["speed_mps"], 3),
        "planned_mps": round(ref.speed_mps * s["speed_scale"], 3),
        "estimated_error_mm": round(1000 * math.hypot(ref.x_m - s["odom_x_m"], ref.y_m - s["odom_y_m"]), 2),
    }


def guard_summary(rows):
    stops = [r["guard"] for r in rows if "guard" in r and "position error" in r["reason"]]
    if not stops:
        return {}
    return {
        "position_stops": len(stops),
        "lag_over_abs_cross": sum(g["lag_mm"] > g["cross_mm"] for g in stops),
        "median": {key: round(median(g[key] for g in stops), 3) for key in stops[0]},
    }


def reason_code(reason):
    for term in ("position error", "yaw error"):
        if term in reason:
            return term
    return reason.split("@")[0]


def compare(rows):
    out = {}
    for name in (*ROUTES, "all"):
        subset = [r for r in rows if name == "all" or r["route"] == name]
        arms = {arm: {(r["repeat"], r["lane"]): r for r in subset if r["arm"] == arm} for arm in ARMS}
        keys = set.intersection(*(set(a) for a in arms.values()))
        good = [k for k in keys if all(not a[k]["failed"] for a in arms.values())]
        prefix = [k for k in keys if all("first2_cross_rms_mm" in a[k] for a in arms.values())]
        result = dict(pairs=len(keys), common_success=len(good), first2_pairs=len(prefix), arms={})
        for arm, a in arms.items():
            paired = [a[k] for k in sorted(keys)]
            stats = dict(
                stops=sum(r["failed"] for r in paired),
                settle_timeouts=sum(r["reason"] == "settle_timeout" for r in paired),
                reasons=dict(Counter(reason_code(r["reason"]) for r in paired if r["failed"])),
                worst_rpm=max((r["peak_wheel_rpm"] for r in paired), default=None),
            )
            if name != "all" and (guards := guard_summary(paired)):
                stats["guard"] = guards
            if prefix:
                stats["first2_cross_rms_mm"] = round(mean(a[k]["first2_cross_rms_mm"] for k in prefix), 3)
            if paired:
                stats["progress_pct"] = round(mean(r.get("progress_pct", 0.0) for r in paired), 2)
                if name == "straight_900":
                    for metric in ("cruise_s", "wheel_cruise_s"):
                        stats[metric] = round(mean(r.get(metric, 0.0) for r in paired), 3)
            if good:
                for metric in (
                    "xy_rms_mm",
                    "cross_rms_mm",
                    "cross_peak_mm",
                    "end_mm",
                    "odom_peak_mm",
                    "yaw_peak_deg",
                    "elapsed_s",
                    "min_scale",
                ):
                    stats[metric] = round(mean(a[k][metric] for k in good), 3)
            result["arms"][arm] = stats
        out[name] = result
    return out


def candidate_pairs(rows):
    """Secondary paired sample, since current may stop before either candidate."""
    result = {}
    for route in ROUTES:
        by_arm = {
            a: {
                (r["repeat"], r["lane"]): r
                for r in rows
                if r["arm"] == a and r["route"] == route and not r["failed"]
            }
            for a in ("176", "177")
        }
        shared = by_arm["176"].keys() & by_arm["177"].keys()
        if shared:
            result[route] = {"pairs": len(shared)}
            for arm, runs in by_arm.items():
                result[route][arm] = {
                    metric: round(mean(runs[k][metric] for k in shared), 3)
                    for metric in ("cross_rms_mm", "cross_peak_mm", "end_mm", "odom_peak_mm")
                }
    return result


def friction_groups(rows):
    """Keep straight-line stops and wheel dwell separate from the three figure eights."""
    result = {}
    for mu in FRICTIONS:
        selected = [r for r in rows if r["friction"] == mu]
        eights = [r for r in selected if r["route"].startswith("eight_")]
        result[str(mu)] = {
            "eight": compare(eights)["all"],
            "straight_900": compare(selected)["straight_900"],
        }
    return result


def run(args, cases, evaluate):
    output = args.output.resolve()
    reference = json.loads(field.REFERENCE.read_text())
    files = [
        ROUTE,
        MODEL,
        field.REFERENCE,
        Path(field.__file__),
        Path(__file__),
        HERE / "lab_curve_night.py",
        HERE / "lab_batch.py",
        HERE / "lab_translation_odometry.py",
        HERE / "drive.py",
        HERE / "odom_roller_contact.py",
        args.usd,
        args.library,
        args.f405_library,
        Path(sys.modules["trajectory_follower"].__file__),
        Path(path_planner.__file__),
    ]
    drive_contact = "cylinder"
    contract = dict(
        drive_contact=drive_contact,
        contact="original_odom_convex_hull",
        usd_sha256=args.model_layers,
        cruise_mps=CRUISE,
        sha256={p.name: sha256(p.read_bytes()).hexdigest() for p in files},
        trace_columns=TRACE,
        field_reference=dict(date=reference["date"], current_only=True,
                             routes={k: {n: v for n, v in ref.items() if n != "samples"}
                                     for k, ref in reference["routes"].items()}),
        cases=cases,
        routes={name: plan_spec(name) for name in ROUTES},
        arms=ARMS,
        repeats=len(ROUTES),
        feedback="F405",
        figure_eight_profile=dict(radius_limit_m=PROFILE_MOVE_M, yaw_limit_deg=PROFILE_YAW_DEG,
                                  speed_limit_mps=PROFILE_SPEED_MPS, rest_s=REST_S, timeout_s=STEP_LIMIT_S),
        scoring="PhysX",
        period_s=PERIOD,
    )
    path = output / "validation-contract.json"
    if path.exists() and json.loads(path.read_text()) != contract:
        raise ValueError("Changed validation inputs; use a fresh output directory")
    save(path, contract)
    data = output / "batches"
    data.mkdir(exist_ok=True)
    rows = []
    schedule = [(i, arm) for i in range(len(ROUTES)) for arm in list(ARMS)[i % 3 :] + list(ARMS)[: i % 3]]

    def publish(status):
        save(
            output / "summary.json",
            dict(
                task_id="curve_tracking",
                profile="f405_validation",
                backend=f"Isaac Lab CUDA {len(cases)}",
                status=status,
                completed_runs=len(rows),
                planned_runs=len(schedule) * len(cases),
                conditions=dict(
                    drive_contact=drive_contact,
                    friction=FRICTIONS,
                    feedback="F405",
                    scoring="PhysX",
                    curve_slowdown=True,
                    eight_radius_m=0.8,
                    straight_m=18,
                    guard_mm=150,
                    guard_deg=15,
                    figure_eight_profile=contract["figure_eight_profile"],
                    cruise_mps=CRUISE,
                    wheel_radius_m=WHEEL_RADIUS,
                    contact=contract["contact"],
                    model_validation="Reference only. The current controller must reproduce field logs before candidate selection.",
                    cruise="longest continuous measured ±5% of planned 900 rpm (body and all 3 wheels separately) during planned >=99%, including stops",
                    scoring_sets="all triples for stops, progress, cruise and worst rpm; first2_pairs for 2s prefix; common_success for full errors",
                    repeats="planned: 4 different physical lanes per route and friction, no random seeds",
                ),
                by_friction=friction_groups(rows),
                field_reproduction=field.summarize(rows),
                candidate_pairs=candidate_pairs(rows),
                comparison=compare(rows),
            ),
        )

    for batch, (repeat, arm) in enumerate(schedule):
        dest = data / f"{batch:02d}-{arm}.json"
        if not dest.exists():
            if args.until and time.time() >= args.until.timestamp():
                return publish("deadline_reached")
            if args.max_trials and batch >= args.max_trials:
                return publish("partial")
            for c in cases:
                c["preset"] = route_for(c, repeat)
            if getattr(args, "record_links", False):
                measured = evaluate(arm, recording=output / "links" / dest.with_suffix(".npz").name)
            else:
                measured = evaluate(arm)
            for r in measured:
                r.update(repeat=repeat, arm=arm)
                if arm == "current" and r["route"].startswith("eight_"):
                    r["field_match"] = field.match(r, reference["routes"][r["route"]], TRACE)
            save(dest, measured)
        else:
            measured = json.loads(dest.read_text())
        rows.extend({k: v for k, v in r.items() if k != "trace"} for r in measured)
        save(output / "runs.json", rows)
        publish("completed" if batch + 1 == len(schedule) else "running")
        print(
            f"batch={batch} arm={arm} stops={sum(r['failed'] for r in measured)} runs={len(rows)}", flush=True
        )
