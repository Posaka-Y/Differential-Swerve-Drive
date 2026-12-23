"""Fast cross-check with the identified wheel response and planar tire model."""
import argparse
import cmath
import csv
import ctypes as ct
import math
import sys
from collections import deque
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from trench_night_plan import LocalPlan
from trench_lidar import LaserFeedback
from trench_ramp import GRID, passage
from tools.fullrate.step3_control import TICK, library, parameters


def trial(case, profile=None, speed=2., *, gentle=False):
    config, shift, supply = case
    a, b, cap = config
    route = dict(speed=speed, accel=a, brake=b, cap=cap, supply=supply) if speed == 2. else dict(speed=speed)
    lane = dict(trench=route, mirrored=False,
                timber_shift_m=shift, seed=20261223)
    plan = LocalPlan(lane)
    if gentle:
        from dsd_ros2.trajectory import FieldLaps
        if supply or speed != 2. or (a, b) != (.95, .65) or cap not in (1., 1.2):
            raise ValueError("expected standard field case")
        plan.plan = FieldLaps((cap,), None, gentle=True).laps[0]
        plan.duration_s = plan.plan.duration
    laser = LaserFeedback(plan, lane)
    status = {}
    used = south_used = 0
    lib = library()
    handle = lib.step3_create(parameters("contact"), 0.)
    if not handle:
        raise ValueError("invalid plant")
    pending = deque([plan.frame]*8)
    u, y = (ct.c_double*15)(), (ct.c_double*9)()
    trace = []
    south, stops, holds, cross = [], [], [], []
    peak = guard = angle = 0.
    reason = "complete"
    try:
        for k in range(math.ceil(plan.duration_s/TICK)):
            t = k*TICK
            pos = complex(y[0], y[1])
            if k%2 == 0:
                # 100 Hz odometry with the STEP3 0.6% scale discrepancy.
                measured = 1.006*pos
                heading = y[2]
                velocity, omega = complex(y[3], y[4]), y[5]
                laser.sense(k*5, pos.real, pos.imag, heading+math.pi/2)
                laser.update(k*5, (measured.real, measured.imag, heading), status)
            # Commands have a 40 ms lead. Compare current guard in the latest frame.
            pending.append(plan.frame)
            offset, yaw = pending.popleft()
            r = plan.plan.sample(t)
            target = offset-cmath.exp(1j*yaw)*r.position
            err = abs(pos+r.position)
            peak = max(peak, err)
            angle = max(angle, abs(heading-plan.frame[1]), abs(y[2]))
            if k%2 == 0:
                g = plan.sample(t)
                guard = max(guard, abs(measured-complex(g.x_m, g.y_m)))
            trace.append((t, pos.real*1000, pos.imag*1000))
            if max(guard, peak) > .060 or angle > math.radians(5):
                reason = "limit"
                break
            age = 0. if profile == "r15" else (k%2)*TICK
            world_v = velocity*cmath.exp(1j*heading)
            current = measured + age*world_v
            v, acc = -r.velocity, -r.acceleration
            if profile:
                if 11 <= t <= 12.5:
                    south.append(((current-target)*v.conjugate()).real/abs(v))
                if (plan.plan.home-pos).real <= 5.038:
                    cross.append(abs((pos+r.position).imag))
                for start, travel in zip(plan.plan.starts, plan.plan.travel):
                    rest = t-start-travel
                    if -1e-9 <= rest < TICK-1e-9:
                        stops.append(err)
                    if .5 <= rest < 1.:
                        holds.append(err)
            # As in the Central core, leave current FF and stationary references alone.
            # A 60 ms chunk starts every 20 ms with 40 ms lead. At the
            # send boundary, the newest chunk may still be in transit.
            frame = pending[3] if profile == "b40_lag" else pending[-1]
            eligible = (profile in ("b40", "b40_lag") and abs(v) >= .001
                        and np.float32(frame[1]) == np.float32(yaw))
            h = .04 if eligible else 0.
            future = plan.plan.sample(t+h) if h else r
            if h:
                used += 1
                south_used += 11 <= t <= 12.5
                target = frame[0]-cmath.exp(1j*yaw)*future.position
            predicted = current + h*world_v
            u[:] = (predicted.real, predicted.imag, heading+(age+h)*omega,
                    velocity.real, velocity.imag, omega, target.real, target.imag, yaw,
                    -future.velocity.real, -future.velocity.imag, v.real, v.imag, acc.real, acc.imag)
            if not lib.step3_tick(handle, u, y):
                raise RuntimeError("allocation failed")
    finally:
        lib.step3_destroy(handle)
    data = np.array(trace)
    if not np.isfinite(data).all():
        raise ValueError("nonfinite trace")
    x, z = plan.plan.home.real-data[:,1]/1000, plan.plan.home.imag-data[:,2]/1000
    gap = min(np.hypot(np.maximum(0., np.maximum(l-x, x-r)),
                       np.maximum(0., np.maximum(lo-z, z-hi))).min()
              for l,lo,r,hi in laser.boxes)-.4
    p = passage(data) if reason == "complete" else None
    if profile:
        def mm(value):
            return round(value*1000, 2) if value is not None else None
        return dict(profile=profile, speed=speed, cap=cap, result=reason,
                    south_min=mm(min(south, default=None)), south_max=mm(max(south, default=None)),
                    guard=mm(guard), peak=mm(peak), yaw_deg=round(math.degrees(angle), 3),
                    stop=mm(max(stops, default=None)), hold=mm(max(holds, default=None)),
                    cross=mm(max(cross, default=None)), gap=mm(gap),
                    home=mm(abs(pos)) if reason == "complete" else None, preview_ticks=used, south_ticks=south_used)
    returns = {}
    if supply:
        for n, j in zip((3,4,2,1), plan.plan.entry_legs, strict=True):
            end = plan.plan.starts[j+1]+plan.plan.travel[j+1]+1.
            idx = (data[:,0] >= end-.1) & (data[:,0] < end)
            distance = np.hypot(x[idx]-plan.plan.station.real, z[idx]-plan.plan.station.imag)
            returns[f"return{n}_mm"] = (round(distance.max()*1000, 2)
                                        if len(distance) and data[-1,0] >= end-.01 else None)
    return dict(**returns, accel=a, brake=b, cap=cap, shift_mm=shift*1000, result=reason,
                plan_s=round(plan.duration_s, 2), guard_mm=round(guard*1000, 2),
                true_mm=round(peak*1000, 2), yaw_deg=round(math.degrees(angle), 3),
                gap_mm=round(gap*1000, 2), updates=status["updates"],
                in_mps=round(np.mean(p[0]), 3) if p else None,
                out_mps=round(np.mean(p[1]), 3) if p else None,
                inside_s=round(sum(p[2]), 3) if p else None)


def paired(case):
    profile, speed, cap = case
    return trial(((.95, .65, cap), 0., False), profile, speed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--supply", action="store_true")
    group.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    with ProcessPoolExecutor(8) as pool:
        writer = None
        cases = [(cfg, shift, args.supply) for shift in (0., .015) for cfg in GRID]
        if args.preview:
            cases = [(p, s, c) for p in ("r15", "b0", "b40", "b40_lag")
                     for s, c in ((2., 1.), (2., 1.2), (1.5, .8))]
        for row in pool.map(paired if args.preview else trial, cases):
            if writer is None:
                writer = csv.DictWriter(sys.stdout, fieldnames=row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
