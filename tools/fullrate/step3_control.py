"""Offline 4-trench feedback sensitivity bench. No ROS or device access."""

import argparse
import csv
import ctypes as ct
import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

from tools.fullrate.trench_sweep import CONTACT_FIELDS, ROOT, TrenchFourSmooth
from tools.localization.eval_trench_lines import TIMBER_BOXES
from tools.localization.step1_replay import propagate, update

REVIEW = ROOT / "output/sim-review"
TICK = 0.005
CENTER = 2.481
HALF = 0.481
# Third trench centre shift, half-width change and tilt over its length (metres).
FIELDS = {
    "nominal": (0, 0, 0),
    "shift": (0.015, 0, 0),
    "wide": (0, 0.015, 0),
    "narrow": (0, -0.015, 0),
    "skew": (0, 0, 0.015),
    "offset_narrow": (-0.015, -0.015, 0.015),
}
CASES = (
    ("A", 0),
    ("B", 0),
    ("B", 20),
    ("B", 40),
    ("E", 0),
    ("E", 20),
    ("E", 40),
    ("D", 40),
    ("B_partial", 40),
)


def timber(x, field):
    shift, change, tilt = FIELDS[field]
    center = CENTER + shift + tilt * np.clip((x - 3.5) / 1.538, -1.0, 1.0)
    return center - HALF - change, center + HALF + change


def clearance(x, y, field):
    # Axis-aligned nominal faces with displaced third-trench boundaries.
    bottom, top = timber(x, field)
    gaps = []
    for name, (l, b, r, t) in TIMBER_BOXES.items():
        if name in ("East", "West"):
            continue
        if name == "Bay1_North":
            b, t = bottom - 0.038, bottom
        if name == "Bay2_South":
            b, t = top, top + 0.038
        if name in ("Bay1_West", "Bay1_East"):
            t = bottom - 0.038
        if name in ("Bay2_West", "Bay2_East"):
            b = top + 0.038
        dx = np.maximum(0, np.maximum(l - x, x - r))
        dy = np.maximum(0, np.maximum(b - y, y - t))
        gaps.append(np.hypot(dx, dy))
    return np.min(gaps, axis=0) - 0.400


@lru_cache(None)
def library():
    lib = ct.CDLL(str(ROOT / "central_firmware/build/host/sil/libstep3_plant.so"))
    array = ct.POINTER(ct.c_double)
    lib.step3_create.argtypes = [array, ct.c_double]
    lib.step3_create.restype = ct.c_void_p
    lib.step3_destroy.argtypes = [ct.c_void_p]
    lib.step3_destroy.restype = None
    lib.step3_tick.argtypes = [ct.c_void_p, array, array]
    lib.step3_tick.restype = ct.c_int
    return lib


def parameters(contact):
    model = json.loads((REVIEW / "drive-response-20261222/model.json").read_text())
    tires = json.loads(
        (REVIEW / "tire-contact-20261222" / (contact + ".json")).read_text()
    )
    p = [
        v
        for unit in model["parameters"]
        for axis in ("rpm", "angle")
        for v in unit[axis]
    ]
    if len(p) != 24 or model["period_s"] != TICK:
        raise ValueError("invalid response model")
    return (ct.c_double * 31)(*p, *(tires[k] for k in CONTACT_FIELDS))


@lru_cache(None)
def route(team, speed, field_margin=False):
    plan = TrenchFourSmooth(speed, team, field_margin=field_margin)
    return references(plan, team)


def references(plan, team):
    yaw = math.pi if team == "blue" else 0.0
    axis = complex(math.cos(yaw), -math.sin(yaw))
    refs = []
    for k in range(math.ceil(plan.duration / TICK) + 9):
        r = plan.sample(k * TICK)
        v = r.velocity * axis
        a = r.acceleration * axis
        refs.append(
            (r.position.real, r.position.imag, yaw, v.real, v.imag, a.real, a.imag)
        )
    return plan.home, np.array(refs)


def run(
    team,
    speed,
    field,
    mode,
    horizon,
    contact="contact",
    seed=17,
    field_margin=False,
    *,
    plan=None,
    observe=None,
):
    if (mode, horizon) not in CASES:
        raise ValueError("unknown strategy")
    home, ref = (
        route(team, speed, field_margin) if plan is None else references(plan, team)
    )
    n = len(ref) - 9
    history = np.zeros((n + 1, 9))
    history[0, 2] = ref[0, 2]
    rng = np.random.default_rng(seed)
    noise = rng.normal(size=(n, 3)) * [0.004, 0.004, 0.001]
    lib = library()
    handle = lib.step3_create(parameters(contact), ref[0, 2])
    if not handle:
        raise ValueError("invalid plant")
    u = (ct.c_double * 15)()
    out = (ct.c_double * 9)()
    # Common 100 Hz odometry with a 0.6% scale error. Synthetic map fixes
    # arrive at 40 Hz after 30 ms, sampled from the historical plant pose.
    odom = history[:, :3].copy()
    P = np.diag([0.05, 0.05, 0.05]) ** 2
    anchor = 0
    posterior = history[0, :3].copy()
    correction = np.zeros(3)
    soft = np.zeros(3)
    pending = np.zeros((n + 8, 3))
    fresh = False
    records = []
    forecasts = []
    reason = "complete"
    try:
        for i in range(n):
            p = history[i, :3]
            odom[i] = p
            odom[i, :2] *= 1.006
            # Receipt at a 10 ms boundary. Never consume a newer pose.
            k = max(0, (i - 1) // 2 * 2)
            if i >= 6 and (i - 6) % 5 == 0:
                j = i - 6
                obs = history[j, :3] + noise[j]
                x, y = obs[0] + home.real, obs[1] + home.imag
                partial = 1.962 < x < 5.038
                if partial and abs(y - CENTER) < HALF:
                    low, high = timber(x, field)
                    # Alternately favour either wall as visibility changes.
                    obs[1] -= low - 2.0 if (j // 100) % 2 else high - 2.962
                    # The matcher assumes horizontal timber, so a tilted face
                    # biases its yaw observation as well as its normal distance.
                    obs[2] -= math.atan(FIELDS[field][2] / 1.538)
                if mode in ("D", "E"):
                    if mode == "D" and partial:
                        fresh = False
                    else:
                        posterior, P = propagate(
                            posterior, P, odom[anchor], odom[j], (j - anchor) * TICK
                        )
                        posterior, P = update(
                            posterior, P, (*obs, 0.0, float(partial), 0.010)
                        )
                        anchor = j
                        correction = posterior - odom[j]
                else:
                    innovation = obs - odom[j] - correction
                    if partial:
                        innovation[0] = 0
                    correction += 0.5 * innovation
                fresh = not partial or mode in ("E", "B_partial")
            if i % 4 == 0:
                if fresh:
                    delta = correction - soft
                    length = math.hypot(*delta[:2])
                    if length <= 0.35 and abs(delta[2]) <= 0.25:
                        soft[:2] += delta[:2] * min(1.0, 0.002 / max(length, 1e-12))
                        soft[2] += max(-0.002, min(0.002, delta[2]))
                pending[i + 8 : i + 12] = soft
            # Guard uses current estimate and latest correction, never a future pose.
            theta = odom[k, 2]
            vx, vy, omega = history[k, 3:6]
            dt = 0 if mode == "A" else (i - k) * TICK
            vxw = math.cos(theta) * vx - math.sin(theta) * vy
            vyw = math.sin(theta) * vx + math.cos(theta) * vy
            measured = odom[k] + [dt * vxw, dt * vyw, dt * omega]
            estimate = measured + soft
            true_err = math.hypot(*(p[:2] - ref[i, :2]))
            guard = math.hypot(*(estimate[:2] - ref[i, :2]))
            records.append(
                (
                    true_err,
                    guard,
                    math.hypot(*(p[:2] - estimate[:2])),
                    math.hypot(*(p[:2] - history[k, :2])),
                    abs(p[2] - ref[i, 2]),
                )
            )
            if guard > 0.060 or abs(estimate[2] - ref[i, 2]) > math.radians(5):
                reason = "estimate_limit"
                break
            if true_err > 0.060 or abs(p[2] - ref[i, 2]) > math.radians(5):
                reason = "truth_limit"
                break
            # Compare preview to a reference at the SAME instant. Only the
            # feedback term sees preview. Current feedforward is unchanged.
            h = horizon * 0.001
            u[:3] = measured + pending[i] + [h * vxw, h * vyw, h * omega]
            forecasts.append((u[0], u[1]))
            u[3:6] = history[k, 3:6]
            u[6:11] = ref[i + horizon // 5, :5]
            u[11:] = ref[i, 3:]
            if not lib.step3_tick(handle, u, out):
                raise RuntimeError("allocation")
            history[i + 1] = out
    finally:
        lib.step3_destroy(handle)
    trace = np.asarray(records)
    path = history[: len(trace)]
    x, y = path[:, 0] + home.real, path[:, 1] + home.imag
    if observe is not None:
        observe(ref[: len(trace)], path, trace)
    gap = clearance(x, y, field)
    if not np.isfinite(path).all():
        raise ValueError("nonfinite state")
    rms = np.sqrt(np.mean(path[1:, 6:] ** 2, axis=0))
    skip = horizon // 5
    diffs = (
        np.asarray(forecasts)[: len(path) - skip]
        - path[skip : skip + len(forecasts), :2]
    )
    preview_rms = np.sqrt(np.mean(np.sum(diffs**2, axis=1)))
    wall = 6.962 - x if team == "blue" else x - 0.038
    # Compare the return against the prior observed east-wall contact distance.
    returning = np.arange(len(trace)) > len(ref) // 2
    return {
        "team": team,
        "speed": speed,
        "field": field,
        "mode": mode,
        "preview_ms": horizon,
        "contact": contact,
        "seed": seed,
        "result": reason,
        "elapsed_s": i * TICK,
        "peak_mm": trace[:, 0].max() * 1000,
        "guard_mm": trace[:, 1].max() * 1000,
        "estimate_mm": trace[:, 2].max() * 1000,
        "age_mm": trace[:, 3].max() * 1000,
        "yaw_deg": math.degrees(trace[:, 4].max()),
        "alloc_rms": rms[0],
        "track_rms": rms[1],
        "contact_rms": rms[2],
        "timber_mm": gap.min() * 1000,
        "side_center_mm": min((x - 0.038).min(), (6.962 - x).min()) * 1000,
        "preview_rms_mm": preview_rms * 1000,
        "return_wall_mm": wall[returning].min() * 1000 if np.any(returning) else None,
        "final_mm": trace[-1, 0] * 1000 if reason == "complete" else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--stress",
        action="store_true",
        help="weak braking and repeat noise seeds on blue 1.5",
    )
    parser.add_argument(
        "--field-margin",
        action="store_true",
        help="use the inset field home and A/B20/B40",
    )
    args = parser.parse_args()
    with args.output.open("w") as f:
        writer = None
        if args.stress:
            jobs = [
                ("blue", 1.5, field, c, seed)
                for field in ("nominal", "offset_narrow")
                for c, seed in (("weak-braking", 17), ("contact", 18), ("contact", 19))
            ]
        else:
            jobs = [
                (team, speed, field, "contact", 17)
                for team in ("blue", "red")
                for speed in (1.0, 1.5, 2.0)
                for field in FIELDS
            ]
        for team, speed, field, c, seed in jobs:
            for mode, h in CASES:
                if args.field_margin and (mode, h) not in (
                    ("A", 0),
                    ("B", 20),
                    ("B", 40),
                ):
                    continue
                row = run(team, speed, field, mode, h, c, seed, args.field_margin)
                if args.field_margin:
                    row["field_margin"] = True
                if not writer:
                    writer = csv.DictWriter(f, list(row), lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
            f.flush()
