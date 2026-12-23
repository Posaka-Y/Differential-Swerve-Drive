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


def trial(case):
    config, shift, supply = case
    a, b, cap = config
    lane = dict(trench=dict(speed=2., accel=a, brake=b, cap=cap, supply=supply), mirrored=False,
                timber_shift_m=shift, seed=20261223)
    plan = LocalPlan(lane)
    laser = LaserFeedback(plan, lane)
    status = {}
    lib = library()
    handle = lib.step3_create(parameters("contact"), 0.)
    if not handle:
        raise ValueError("invalid plant")
    pending = deque([plan.frame]*8)
    u, y = (ct.c_double*15)(), (ct.c_double*9)()
    trace = []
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
            predicted = measured + (k%2)*TICK*velocity*cmath.exp(1j*heading)
            v, acc = -r.velocity, -r.acceleration
            u[:] = (predicted.real, predicted.imag, heading+(k%2)*TICK*omega,
                    velocity.real, velocity.imag, omega, target.real, target.imag, yaw,
                    v.real, v.imag, v.real, v.imag, acc.real, acc.imag)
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--supply", action="store_true")
    args = parser.parse_args()
    with ProcessPoolExecutor(8) as pool:
        writer = None
        for row in pool.map(trial, [(cfg, shift, args.supply) for shift in (0., .015) for cfg in GRID]):
            if writer is None:
                writer = csv.DictWriter(sys.stdout, fieldnames=row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
