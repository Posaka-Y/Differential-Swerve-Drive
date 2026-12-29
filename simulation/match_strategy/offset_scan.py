"""Blind static scan-to-retake sensitivity. No sensor or controller settings are changed."""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from tools.localization import lidar_mesh_basket_sim as sim

from .displaced import LOOK_BACK, home, minus, plus, route, turn
from .geometry import LANES, RIM, WALLS
from .offset_study import classify

NATIVE = sim.START + sim.STEP * np.arange(sim.N)
VISIBLE = np.abs(NATIVE) <= math.pi / 2 + 1e-8
MOUNT = float(sim.XYZ[0])
LEVELS = (-325, -300, -250, -150, -50, 0, 50, 150, 250, 300, 325)
X_SHIFT = (-45, 0, 45)


def timber(pose):
    """First intersection with the 16 timber rectangles, and the normal axis for fitting."""
    x, y, h = pose
    orig = np.array([x + MOUNT * math.cos(h), y + MOUNT * math.sin(h)])
    dx, dy = np.cos(h - NATIVE), np.sin(h - NATIVE)
    sx = np.where(np.abs(dx) < 1e-10, 1e-10, dx)
    sy = np.where(np.abs(dy) < 1e-10, 1e-10, dy)
    dist = np.full(sim.N, np.inf)
    face = np.full(sim.N, -1)
    for j, (xlo, ylo, xhi, yhi) in enumerate(WALLS):
        a, b = (xlo - orig[0]) / sx, (xhi - orig[0]) / sx
        c, d = (ylo - orig[1]) / sy, (yhi - orig[1]) / sy
        tx, ty = np.minimum(a, b), np.minimum(c, d)
        t = np.maximum(tx, ty)
        valid = (t > 0) & (t <= np.minimum(np.maximum(a, b), np.maximum(c, d))) & (t < dist)
        dist[valid] = t[valid]
        face[valid] = 2 * j + (ty[valid] > tx[valid])
    return dist, face


def register(raw, nominal):
    """Estimate scanner SE(2) pose and range scale using only stationary wood in the map."""
    x, y, h = nominal
    k = 1.0
    for threshold in (0.095, 0.045, 0.022, 0.012):
        model, face = timber((x, y, h))
        normal = face % 2
        vx, vy = np.cos(h - NATIVE), np.sin(h - NATIVE)
        proj = np.where(normal == 0, vx, vy)
        # Trim near edges and grazing incidence. The foreground basket and
        # floor supplies are not known to the fit.
        mask = (
            VISIBLE
            & (face >= 0)
            & (face == np.roll(face, -2))
            & (face == np.roll(face, 2))
            & (np.abs(proj) > 0.40)
            & (model > 0.36)
            & (model < 3.65)
            & (np.abs(raw * k - model) < threshold)
        )
        if mask.sum() < 60:
            return None
        err = (raw * k - model) * proj
        rot = np.where(normal == 0, -MOUNT * math.sin(h) - raw * k * vy, MOUNT * math.cos(h) + raw * k * vx)
        A = np.column_stack([normal == 0, normal == 1, rot, raw * proj])[mask]
        delta, _, rank, s = np.linalg.lstsq(A, -err[mask], rcond=None)
        if rank != 4 or s[0] > 35 * s[-1]:
            return None
        x, y, h, k = (np.array([x, y, h, k]) + delta).tolist()
        if math.dist((x, y), nominal[:2]) > 0.050 or abs(h - nominal[2]) > 0.05 or abs(k - 1) > 0.05:
            return None
    rms = math.sqrt(np.mean((A @ delta + err[mask]) ** 2))
    if rms > 0.006:
        return None
    return (x, y, h), k


def observe(raw, pose, scale, g):
    # Use the native, inverted static scan like the ROS detector. Reject
    # ambiguous associations. Never choose the object closest to truth.
    items = sim.objects.detect(NATIVE, [raw * scale], np.full(sim.N, np.nan))
    x, y, h = pose
    candidates = []
    for d in items:
        if d["kind"] != "basket":
            continue
        spot = plus((x, y), turn((d["cx"] + MOUNT, -d["cy"]), h))
        if g["mouth"] + 0.09 <= spot[0] <= g["mouth"] + 0.5 and abs(spot[1] - g["y"]) <= 0.40:
            candidates.append(spot)
    return candidates[0] if len(candidates) == 1 else None


def foreground_center(scans, g, nominal, strict=False):
    """Estimate an isolated mesh rim from its angular width and earliest echoes.

    Uses all three stationary sweeps. No truth label, centre or simulated
    radius enters the estimator. The optical expansion (4 mm at the edge)
    and the front quantile are bench hypotheses, not firmware constants.
    """
    middle = np.median(scans, axis=0)
    correction = register(middle, nominal)
    if correction is None:
        return None
    pose, scale = correction
    x, y, h = pose
    wall, _ = timber(pose)
    ranges = middle * scale
    a = h - NATIVE
    xx = x + MOUNT * math.cos(h) + ranges * np.cos(a)
    yy = y + MOUNT * math.sin(h) + ranges * np.sin(a)
    fg = (
        VISIBLE
        & (ranges > sim.objects.MIN_RANGE)
        & (ranges < wall - 0.02)
        & (np.abs(xx - home(g)[0]) < 0.34)
        & (np.abs(yy - g["y"]) < 0.49)
    )
    idx = np.flatnonzero(fg)
    if len(idx) < 40:
        return None
    candidates = []
    for group in np.split(idx, np.flatnonzero(np.diff(idx) > 5) + 1):
        if len(group) < 40:
            continue
        lo, hi = group[0], group[-1]
        if max(abs(NATIVE[lo]), abs(NATIVE[hi])) >= math.radians(89.0):
            continue
        bearing = -0.5 * (NATIVE[lo] + NATIVE[hi])
        s = math.sin((hi - lo) * sim.STEP / 2)
        if not 0.115 < s < 0.34:
            continue
        centre = group[np.abs(np.sin(-NATIVE[group] - bearing)) < 0.83 * s]
        rho = np.asarray(scans)[:, centre] * scale
        phi = -NATIVE[centre] - bearing
        # Solve |D - ray|² = (D sin(half angle) - footprint)².
        # Positive errors from rear wires and delayed echoes form a long tail.
        edge = 0.004
        t = rho * np.cos(phi) - edge * s
        disc = t * t - (1 - s * s) * (rho * rho - edge * edge)
        inferred = (t + np.sqrt(np.maximum(0.0, disc))) / (1 - s * s)
        radii = inferred * s - edge
        mask = (disc > 0) & (radii > 0.111) & (radii < 0.142) & (rho > 0.35) & (rho < wall[centre] - 0.015)
        if np.count_nonzero(mask) < 24:
            continue
        # All three sweeps must agree now. A median alone could silently
        # accept the previous location if the object moves on sweep three.
        if min(mask.sum(axis=1)) < 8:
            continue
        distances = [np.quantile(v[m], 0.025) for v, m in zip(inferred, mask)]
        if np.ptp(distances) > (0.005 if strict else 0.012):
            continue
        edges = []
        for sweep in scans:
            close = (sweep * scale < wall - 0.02) & (sweep * scale > 0.35) & (sweep * scale < 1.15) & VISIBLE
            test = np.flatnonzero(close[max(0, lo - 26) : hi + 27]) + max(0, lo - 26)
            if len(test) < 35:
                break
            edges.append([test[0], test[-1]])
        if len(edges) != 3 or np.max(np.ptp(edges, axis=0)) > (1 if strict else 3):
            continue
        dist = float(np.quantile(inferred[mask], 0.025)) - 0.001
        support = (mask & (np.abs(inferred - dist) < 0.013)).any(0)
        if support.sum() < 12 or not (
            np.any(support & (phi < -0.30 * s)) and np.any(support & (phi > 0.30 * s))
        ):
            continue
        value = plus((x, y), turn((MOUNT + dist * math.cos(bearing), dist * math.sin(bearing)), h))
        if g["mouth"] + 0.09 <= value[0] <= g["mouth"] + 0.5 and abs(value[1] - g["y"]) <= 0.40:
            candidates.append(value)
    return candidates[0] if len(candidates) == 1 else None


def isolated_center(scans, nominal, center):
    """Veto occluded or interrupted sightlines, even for a stable rim fit.

    A short return may be our own chassis. Treat the corresponding beams
    as blind, never as a range to a supposed supply. Use only the measured
    scene and a fixed clearance around the known maximum basket radius.
    """
    if center is None:
        return None
    middle = np.median(scans, axis=0)
    correction = register(middle, nominal)
    if correction is None:
        return None
    pose, scale = correction
    x, y = turn(minus(center, pose), -pose[2])
    x -= MOUNT
    d = math.hypot(x, y)
    phi = -NATIVE - math.atan2(y, x)
    sector = np.abs(phi) <= math.radians(35)
    if np.any(sector & ~VISIBLE):
        return None
    wall, _ = timber(pose)
    ranges = middle * scale
    depth = ranges * np.cos(phi)
    transverse = ranges * np.sin(phi)
    blind = ~np.isfinite(ranges) | (ranges <= sim.objects.MIN_RANGE)
    foreign = (
        (ranges < wall - 0.015)
        & (depth < d)
        & (np.abs(transverse) < 0.22)
        & (np.hypot(d - depth, transverse) > RIM + 0.005)
    )
    bad = sector & (blind | foreign)
    if np.any(bad[:-2] & bad[1:-1] & bad[2:]):
        return None
    return center


def estimate(scans, g, nominal, fitted):
    found = []
    for raw in scans:
        correction = register(raw, nominal) if fitted else (nominal, 1.0)
        if correction is None:
            continue
        v = observe(raw, *correction, g)
        if v is not None:
            found.append(v)
    if len(found) < 2:
        return None
    center = tuple(np.median(found, axis=0).tolist())
    if max(math.dist(c, center) for c in found) > 0.010:
        return None
    return center


def result(n, g, truth, estimate, delta):
    if estimate is None:
        return {"status": "no_fix"}
    error = 1000 * math.dist(estimate, truth)
    try:
        path = route(n, estimate)
    except ValueError:
        return {"status": "outside", "error": error}
    # Closed-form bound for an assumed norm error up to 5 mm in addition
    # to the 5 mm geometric clearance. The bound is a hypothesis to test.
    if not path.allowed(0.005):
        return {"status": "margin", "error": error}
    # Inject a shared independent XY residual after observation. This is
    # relative object motion seen by the gripper, not known to the policy.
    relative = minus(truth, delta)
    status = classify(path, relative, bound=0.005)
    margins = path.errors(relative)
    return {
        "status": status,
        "error": error,
        "at_grip": 1000 * math.dist(estimate, relative),
        "predicted_gap_mm": 1000 * path.swept_front_gap(estimate),
        "actual_gap_mm": float(margins["front_mm"]),
        "radial_mm": float(margins["radial_mm"]),
        "tangent_deg": float(margins["tangent_deg"]),
    }


def one_case(job):
    side, no, x, y, seed, bias, condition = job
    n = 3 - no if side else no
    g = LANES[n]
    local_y = y * (1 - 2 * side)
    true = plus(home(g), (x / 1000.0, local_y / 1000.0))
    # The manual cue is only a lateral direction. No numerical offset or
    # ground-truth centre is supplied to either the detector or the route.
    sign = 1 if local_y > 0 else -1
    rng = np.random.default_rng(seed)
    radius = rng.uniform(0.118, 0.129) if condition != "stress" else rng.uniform(0.1175, 0.14)
    optics = replace(
        sim.Optics(), wire_pitch=rng.uniform(0.009, 0.016), mix=rng.uniform(0.05, 0.20), bias=bias
    )
    phase = rng.uniform(0, 2 * math.pi)
    err = rng.normal(0.0, (0.004, 0.004, math.radians(0.4)))
    motion = rng.normal(0.0, 0.002, size=2)
    if condition == "stress":
        # Unknown optical/installation error and a different return model.
        optics = replace(
            optics,
            wire_pitch=rng.uniform(0.009, 0.018),
            mix=rng.uniform(0.1, 0.32),
            spot_sigma_rad=rng.uniform(0.001, 0.003),
            spot_sigma_m=rng.uniform(0.001, 0.002),
        )
        err *= 2.0
        motion *= 2.0
    # The same floor ball for all viewing directions. Its presence is
    # unknown to both the pose and basket fitters.
    block = condition in ("ball", "empty")
    ray = minus(true, (g["stage"][0] - LOOK_BACK + MOUNT, g["y"]))
    a = math.atan2(ray[1], ray[0])
    sphere = plus(true, turn((-0.205, -0.045), a))
    outcomes = {}
    for label, angle, back in [
        ("gate", -45, 0.0),
        ("guided", 45 * sign, 0.0),
        ("retreat", 45 * sign, LOOK_BACK),
        ("straight", 0, LOOK_BACK),
    ]:
        if label == "guided" and sign < 0:
            for form in ("raw", "registered"):
                outcomes[label + "_" + form] = outcomes["gate_" + form]
            continue
        nominal = (g["stage"][0] - back, g["y"], math.radians(angle))
        base = np.add(nominal, err)
        loc = turn(minus(true, base), -base[2])
        targets = {} if condition == "empty" else {"basket": loc}
        if block:
            targets["ball"] = turn(minus(sphere, base), -base[2])
        wall, _ = timber(base)
        scans = []
        noise = np.random.default_rng(seed + 9000000)
        for j in range(3):
            if j == 2 and condition.startswith("moving"):
                # A stale-fix test, not a commanded move during ground contact.
                amount = (
                    0.010 if condition.endswith("_small") else (0.035 if condition == "moving_x" else 0.060)
                )
                delta = (
                    (amount, 0.0)
                    if condition.startswith("moving_x")
                    else (0.0, -amount if local_y > 0 else amount)
                )
                targets["basket"] = turn(minus(plus(true, delta), base), -base[2])
            raw, _, _ = sim.raycast(targets, radius, phase, 0.0, 0.0, noise, optics)
            # Replace the synthetic cylinder with the actual timber. A ray
            # does not continue behind the first solid wall.
            wood = wall * (1 + bias) + noise.normal(0.0, optics.range_noise_m, len(wall))
            scans.append(np.where(VISIBLE, np.minimum(raw, np.round(wood, 3)), np.nan))
        for fit in (False, True):
            observed = estimate(scans, g, nominal, fit)
            tag = label + ("_registered" if fit else "_raw")
            outcomes[tag] = result(n, g, true, observed, motion)
            if fit:
                outcomes[label + "_static"] = result(n, g, true, observed, (0.0, 0.0))
        if label == "gate" and sign < 0:
            outcomes["guided_static"] = outcomes["gate_static"]
        if label in ("straight", "retreat"):
            fresh = foreground_center(scans, g, nominal)
            outcomes[label + "_envelope"] = result(n, g, true, fresh, motion)
            outcomes[label + "_envelope_static"] = result(n, g, true, fresh, (0.0, 0.0))
            if label == "straight":
                tight = foreground_center(scans, g, nominal, True) if fresh is not None else None
                outcomes["settled"] = result(n, g, true, tight, motion)
                outcomes["settled_static"] = result(n, g, true, tight, (0.0, 0.0))
                isolated = isolated_center(scans, nominal, tight)
                outcomes["isolated"] = result(n, g, true, isolated, motion)
                outcomes["isolated_static"] = result(n, g, true, isolated, (0.0, 0.0))
    if condition == "empty" or condition.startswith("moving"):
        # Neither a moving nor a missing target may be counted as pickup.
        for k, v in outcomes.items():
            outcomes[k] = {"status": "rejected" if v["status"] == "no_fix" else "false_fix"}
    return {"side": side, "trench": no + 1, "dx": x, "dy": y, "seed": seed, "results": outcomes}


def aggregate(rows):
    out = {}
    for tag in rows[0]["results"]:
        values = [r["results"][tag] for r in rows]
        s = Counter(v["status"] for v in values)
        errors = [v["error"] for v in values if "error" in v]
        prepared = [v["at_grip"] for v in values if "at_grip" in v]
        out[tag] = {
            "n": len(rows),
            "measured": len(errors) + s["false_fix"],
            "attempts": len(prepared),
            "counts": dict(s),
            "median_mm": round(float(np.median(errors)), 3) if errors else None,
            "p95_mm": round(float(np.quantile(errors, 0.95)), 3) if errors else None,
            "within5": sum(e <= 5.0 for e in prepared),
        }
    return out


def sensitivity(rows, tag="straight_envelope"):
    """No retuning on holdout: fixed candidate bounds and hypothetical jaw windows."""
    candidates = [r["results"][tag] for r in rows]

    def evaluate(bound):
        attempted = [v for v in candidates if v.get("predicted_gap_mm", -1) >= 5 + bound - 1e-6]
        return {
            "radial_bound_mm": bound,
            "attempted": len(attempted),
            "under_margin": sum(v["actual_gap_mm"] < 5 - 1e-6 for v in attempted),
            "proxy": {
                str(mm): sum(
                    v["actual_gap_mm"] >= 5 - 1e-6 and v["radial_mm"] <= mm and v["tangent_deg"] <= 5
                    for v in attempted
                )
                for mm in (3, 5, 10)
            },
            "within_bound": sum(v["at_grip"] <= bound for v in attempted),
        }

    return [evaluate(b) for b in (5, 10, 15, 20)]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=6410000)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--repeats", type=int, default=4)
    args = ap.parse_args()
    if not 1 <= args.workers <= 12 or not 1 <= args.repeats <= 50:
        ap.error("worker or sample count out of range")
    args.out.mkdir(parents=True, exist_ok=False)
    results = {}
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for name, bias in [
            ("plus2", 0.02),
            ("zero", 0.0),
            ("minus2", -0.02),
            ("ball", 0.02),
            ("stress", 0.02),
            ("moving_y", 0.02),
            ("moving_x", 0.02),
            ("moving_y_small", 0.02),
            ("moving_x_small", 0.02),
            ("empty", 0.02),
        ]:
            tasks = [
                (s, i, x, y)
                for s in range(2)
                for i in range(4)
                for x in X_SHIFT
                for y in LEVELS
                for _ in range(args.repeats)
            ]
            rows = list(
                pool.map(
                    one_case, [(*p, args.seed + j, bias, name) for j, p in enumerate(tasks)], chunksize=8
                )
            )
            results[name] = {
                "seed": args.seed,
                "bias": bias,
                "ball_present": name in ("ball", "empty"),
                "all": aggregate(rows),
                "sensitivity": sensitivity(rows),
                "settled_sensitivity": sensitivity(rows, "settled"),
                "isolated_sensitivity": sensitivity(rows, "isolated"),
                "trench": {i: aggregate([r for r in rows if r["trench"] == i]) for i in range(1, 5)},
                "lateral": {y: aggregate([r for r in rows if r["dy"] == y]) for y in LEVELS},
            }
            print(
                name,
                [
                    (k, v["measured"], v["counts"].get("pass", 0), v["p95_mm"])
                    for k, v in results[name]["all"].items()
                ],
                flush=True,
            )
            (args.out / (name + ".jsonl")).write_text(
                "".join(json.dumps(r, allow_nan=False) + "\n" for r in rows)
            )
            (args.out / "summary.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
