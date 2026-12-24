"""ROS planner packets -> canonical V3 core and shadow Drive -> identified planar response."""

import csv
import ctypes as ct
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from dsd_ros2.trajectory import GentleFour, TrenchFourSmooth, chunk
from trench_lidar import LaserFeedback
from trench_night_plan import LocalPlan
from v3_field_lab import Vec, library

from tools.fullrate.step3_control import parameters
from tools.link import dsd_link as link

ROUTES = {
    "slow": (0.95, 0.65, 1.0),
    "standard": (0.95, 0.65, 1.0),
    "cap": (0.95, 0.65, 1.2),
    "fast": (1.05, 0.72, 1.2),
}


class Blue:
    def __init__(self, plan):
        self.plan = plan

    def sample(self, t):
        r = self.plan.sample(t)
        return r._replace(position=-r.position, velocity=-r.velocity, yaw=0.0)


def trial(
    case, load=None, *, branch=None, tuning="base", stress=1.0,
    initial=(90, 90, 270), accel_scale=1.0, experiment=None,
):
    route, profile, lag, drop, rx = case
    a, b, cap = ROUTES["standard" if route in ("holdout", "gentle") else route]
    lane = {
        "trench": {"speed": 2.0, "accel": a, "brake": b, "cap": cap},
        "mirrored": False,
        "seed": 20261223,
    }
    plan = LocalPlan(lane)
    if tuning == "corner":
        from dsd_ros2.trajectory import FieldBrakeFour

        class Corner(FieldBrakeFour.leg_type):
            rate_max = math.radians(150)

        class CornerPlan(FieldBrakeFour):
            leg_type = Corner

        Corner.high_speed_trench_cap = cap
        Corner.high_speed_tan_max = a
        Corner.high_speed_brake_max = b
        plan.plan = CornerPlan(2.0, "blue", field_margin=True)
        plan.duration_s = plan.plan.duration
    if route in ("slow", "holdout", "gentle"):
        if route == "gentle":
            plan.plan = GentleFour(2.0, "blue", field_margin=True)
        else:
            plan.plan = TrenchFourSmooth(
                1.0 if route == "slow" else 1.5, "blue", field_margin=True
            )
        plan.duration_s = plan.plan.duration
    if accel_scale != 1.0:
        from dsd_ros2.trajectory import FieldBrakeFour

        # Keep brake, segment cap, lateral acceleration and waypoints fixed.
        class ReducedLeg(FieldBrakeFour.leg_type):
            a_tan_max = TrenchFourSmooth.leg_type.a_tan_max * accel_scale
            high_speed_tan_max = a * accel_scale
            high_speed_brake_max = b
            high_speed_trench_cap = cap

        class ReducedPlan(TrenchFourSmooth):
            leg_type = ReducedLeg

        plan.plan = ReducedPlan(1.0 if route == "slow" else 2.0, "blue", field_margin=True)
        plan.duration_s = plan.plan.duration
    blue = Blue(plan.plan)
    laser = LaserFeedback(plan, lane)
    if experiment is not None:
        experiment.setup(laser)
    status = {}
    lib = library()
    ptr = ct.c_void_p
    arr = ct.POINTER(ct.c_double)
    lib.planar_create.argtypes = [arr, ct.c_double]
    lib.planar_create.restype = ptr
    lib.planar_destroy.argtypes = [ptr]
    lib.planar_destroy.restype = None
    lib.planar_tick.argtypes = [ptr, ptr, ct.c_uint64, arr, arr]
    p = parameters("contact")
    for i in range(3):
        p[8 * i + 1] += lag * 0.001
    plant = lib.planar_create(p, 1.028) if load is None else load.plant
    gains = json.loads(Path("config/control_gains.json").read_text())
    if tuning == "kp6":
        gains["kp_yaw"] = gains["yaw6_kp_yaw"]
    elif tuning == "kp5":
        gains["kp_yaw"] = 5.0
    if tuning == "kd":
        gains["kd_yaw"] = 0.15
    if experiment is not None:
        gains["kp_yaw"] = experiment.kp_yaw
    ctx = lib.v3_sim_create(
        Vec(60, -60, 180),
        gains["kp_xy"],
        gains["kp_yaw"],
        gains["max_corr_v_mps"],
        gains["max_corr_omega_rad_s"],
        gains["kd_xy"],
        gains["kd_yaw"],
        gains["feedback_taper_mps"],
        1,
        1200,
    )
    pending = {}
    trace = []
    y = (ct.c_double * 19)()
    u = (ct.c_double * 6)()
    try:
        if not ctx or not plant:
            raise ValueError("initialization")
        fb = profile in ("b40", "map") or profile.startswith("both")
        lead = int(profile[4:]) if profile.startswith(("both", "lead")) else 0
        if not lib.v3_sim_configure_lead(ctx, lead, fb and profile != "b40"):
            raise ValueError("lead")
        if profile != "r15" and not lib.v3_sim_configure_feedback(
            ctx, 40 if fb else 0, 0
        ):
            raise ValueError("feedback")
        seed = Vec(*initial)
        if branch is not None:
            seed = Vec(300, 240 if branch else 60, 180)
            lib.planar_directional.argtypes = [
                ptr,
                arr,
                ct.POINTER(ct.c_float),
                ct.c_double,
                ct.c_double,
            ]
            lib.planar_directional.restype = None
            lib.planar_directional(
                plant, p, seed, stress, 1 / 1.018 if tuning == "unit1" else 1.0
            )
        if not lib.v3_sim_arm_and_seed(ctx, 0, seed):
            raise ValueError("arm")
        duration = plan.duration_s
        if experiment is not None and experiment.seconds is not None:
            duration = min(duration, experiment.seconds + .001)
        for ms in range(0, math.ceil(1000 * duration) + 40, 5):
            t = max(0, ms - 40) * 0.001
            if experiment is not None:
                experiment.transform(ms, y)
            pos = complex(y[0], y[1])
            if ms % 10 == 0:
                u[:] = [1.006 * y[0], 1.006 * y[1], y[2], *y[3:6]]
                laser.sense(ms, pos.real, pos.imag, y[2] + math.pi / 2)
                if experiment is None:
                    laser.update(ms, u[:3], status)
                else:
                    experiment.feedback(ms, u, laser, status)
            if ms % 20 == 0 and not (drop and ms == 11760):
                packet = chunk(
                    blue, ms // 20 + 1, 1, (ms + 40) * 1000, 40000, *plan.frame
                )
                data = (ct.c_float * 36)(
                    *(
                        x
                        for i in range(3)
                        for x in link.SEGMENT.unpack_from(
                            packet, link.CHUNK.size + i * link.SEGMENT.size
                        )
                    )
                )
                pending[ms + rx] = data
            if ms in pending:
                sent = ms - rx
                if not lib.v3_sim_push_chunk(
                    ctx,
                    ms * 1000,
                    sent // 20 + 1,
                    (sent + 40) * 1000,
                    pending.pop(ms),
                    3,
                ):
                    raise ValueError(("packet", ms))
            tick = lib.planar_tick if load is None else load.tick
            if not tick(plant, ctx, ms * 1000, u, y):
                raise ValueError(("tick", ms))
            if ms < 40:
                continue
            r = plan.plan.sample(t)
            g = plan.sample(t)
            guard = abs(complex(*u[:2]) - complex(g.x_m, g.y_m))
            delta = complex(*y[12:14]) - complex(*y[9:11])
            if load is not None and hasattr(load, "position_samples"):
                load.position_samples.append(abs(delta))
            along = delta * (-r.velocity).conjugate() / max(1e-9, abs(r.velocity))
            trace.append(
                [
                    t,
                    pos.real,
                    pos.imag,
                    abs(pos + r.position),
                    guard,
                    along.real,
                    along.imag,
                    abs(r.velocity),
                    abs(y[2] - plan.frame[1]),
                    *y[6:9],
                    *y[14:19],
                    u[2] - y[11],
                    (r.acceleration * r.velocity.conjugate()).real
                    / max(1e-9, abs(r.velocity)),
                ]
            )
    finally:
        lib.v3_sim_destroy(ctx)
        if load is None:
            lib.planar_destroy(plant)
    z = np.array(trace)
    if not np.isfinite(z).all():
        raise ValueError("nonfinite trace")
    t, x, y, err, guard, e, lateral, v, yaw, current, rate, acc = z.T[:12]
    x, y = plan.plan.home.real - x, plan.plan.home.imag - y
    gap = (
        min(
            np.hypot(
                np.maximum(0, np.maximum(l - x, x - r)),
                np.maximum(0, np.maximum(lo - y, y - hi)),
            ).min()
            for l, lo, r, hi in laser.boxes
        )
        - 0.4
    )
    stops = np.array(plan.plan.starts) + plan.plan.travel
    rest = t[:, None] - stops
    window = (t >= 11) & (t <= 12.5) if route not in ("slow", "gentle") else v > 0.3
    moving = v > 0.3

    def mm(x):
        return round(x * 1000, 2)

    flat = moving & (abs(z[:, -1]) < 0.08)
    extra = (
        {}
        if branch is None
        else dict(
            branch=branch,
            tuning=tuning,
            stress=stress,
            yaw_min=round(math.degrees(z[:, 17].min()), 3),
            yaw_max=round(math.degrees(z[:, 17].max()), 3),
            yaw_time=round(t[np.argmax(abs(z[:, 17]))], 3),
            yaw_hold=round(
                math.degrees(
                    abs(z[((rest >= 0.5) & (rest < 1)).any(axis=1), 17]).max()
                ),
                3,
            ),
            clipped=int((rate >= 539.99).sum()),
        )
    )
    if load is not None:
        load.summarize(z, stops)
    if experiment is not None:
        return dict(guard=1000 * guard[::2].max(), updates=status["updates"])
    return dict(
        **extra,
        rx=rx,
        flat=mm(np.median(e[flat])),
        sat=int((current >= 4000).sum()),
        route=route,
        profile=profile,
        lag=lag,
        drop=int(drop),
        seconds=round(plan.duration_s, 2),
        lo=mm(e[window].min()),
        hi=mm(e[window].max()),
        min=mm(e[moving].min()),
        max=mm(e[moving].max()),
        guard=mm(guard[::2].max()),
        peak=mm(err.max()),
        cross=mm(abs(lateral[moving]).max()),
        stop=mm(err[np.searchsorted(t, stops)].max()),
        hold=mm(err[((rest >= 0.5) & (rest < 1)).any(axis=1)].max()),
        home=mm(err[-1]),
        gap=mm(gap),
        yaw=round(math.degrees(yaw.max()), 3),
        raw=int(current.max()),
        rms_peak=round(np.mean(current**2) ** 0.5, 1),
        rate=round(rate.max(), 1),
        acc=round(acc.max(), 1),
        ticks=len(z),
        updates=status["updates"],
        **{
            k: int(z[:, 12 + i].sum())
            for i, k in enumerate(("q20", "q40", "q60", "q80", "used"))
        },
    )


if __name__ == "__main__":
    cases = [
        (r, p, lag, False, 5)
        for r in ROUTES
        for p in (
            "r15",
            "b40",
            "map",
            "lead20",
            "lead40",
            "lead60",
            "lead80",
            "both40",
            "both60",
            "both80",
        )
        for lag in (25, 10, 40)
    ]
    cases += [
        (r, p, 25, True, rx)
        for r in ROUTES
        for p in ("b40", "both40")
        for rx in (5, 25)
    ]
    cases += [("holdout", "r15", 25, False, 5), ("gentle", "b40", 25, False, 5)]
    with ProcessPoolExecutor(10) as pool:
        for i, row in enumerate(pool.map(trial, cases)):
            if not i:
                writer = csv.DictWriter(sys.stdout, fieldnames=row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
