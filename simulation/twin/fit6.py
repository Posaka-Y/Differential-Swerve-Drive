"""Lab v1 calibration. Each batch uses lab.launch's common GPU lock."""

import json
from pathlib import Path

import numpy as np

from simulation.isaac_sim.axle_friction import float_prior

from . import lab, score

LOW = np.array([0.8, 0.5, 0.5, 1])
HIGH = np.array([1.8, 2, 2, 2])
TARGET = np.array([1.32, 1.43, 1.61, 1.68])
KEYS = [k for k in score.PHASE_LIMITS if not k.startswith(("jitter", "band"))]


def candidate(x):
    k, s, b, t = x
    p = float_prior()
    for i in "123":
        d = p["drive_kinetic_nm" + i]
        p["drive_static_nm" + i] = k * d + s * (p["drive_static_nm" + i] - d)
        p["drive_kinetic_nm" + i] *= k
        p["drive_viscous" + i] *= b
        for key in ("steer_static_nm", "steer_kinetic_nm"):
            p[key + i] *= t
    return {"round_treads": True, "parameters": dict(p, lag_ms=3.77, torque_scale=1.0)}


def batch(run, root, xs):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    np.save(root / "x.npy", xs)
    paths = lab.evaluate(run, [candidate(x) for x in xs], root, short=True)
    if not any(paths):
        raise RuntimeError((root / "lane_000/run.json").read_text())
    return paths


def pilot(run, root):
    from scipy.stats import qmc

    xs = LOW + qmc.LatinHypercube(4, seed=6).random(36) * (HIGH - LOW)
    batch(run, root, np.vstack(([TARGET] * 12, xs)))


def read(path):
    with np.load(path) as a:
        return dict(a)


def features(path, leg="out"):
    return score.features(read(path), leg)


def loss(target, sim):
    terms = score.distribution_loss(target, [sim], KEYS)
    val = np.mean(list(terms.values()))
    return val if np.isfinite(val) else np.inf


def samples(root, target, leg="out", skip=0):
    xs = np.load(root / "x.npy")
    rows = []
    for i, x in enumerate(xs):
        path = root / f"lane_{i:03d}/run.npz"
        if i >= skip and path.exists():
            a = features(path, leg)
            rows.append((loss(target, a), x, a["start51_ms"]))
    return sorted(rows, key=lambda r: r[0])


def summary(rows):
    best, x, _ = rows[0]
    if not np.isfinite(best):
        raise ValueError("missing score")
    near = np.array([v for l, v, _ in rows if l <= best + 0.05])
    print("best", best, x, "near", len(near), near.min(0), near.max(0))
    return x, near.min(0), near.max(0)


def inspect(root):
    target = features(root / "lane_000/run.npz")
    repeat = samples(root, target)  # first 12 lanes share the target
    repeated = [r for r in repeat if np.array_equal(r[1], TARGET)]
    print(
        "spread",
        len(repeated),
        np.ptp([r[0] for r in repeated]),
        np.ptp([r[2] for r in repeated]),
    )
    rows = samples(root, target, skip=12)
    summary(rows)
    return target, rows


def save(path, obj):
    path.write_text(
        json.dumps(score.clean(obj), ensure_ascii=False, indent=2, allow_nan=False)
        + "\n"
    )


def validate(run, root, model):
    """One full schedule per lane. Score the two feedback modes together."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=False)
    params = json.loads(Path(model).read_text())
    modes = {"open": False, "closed": True}
    paths = lab.evaluate(
        run, [dict(params, name=m, closed=c) for m, c in modes.items()], root
    )
    real = read(run)
    result = {}
    for m, path in zip(modes, paths, strict=True):
        if path is None:
            raise RuntimeError((root / m / "run.json").read_text())
        sim = read(path)
        report, _ = score.compare(real, sim)
        save(root / m / "score.json", report)
        phase = report["phase_score"]
        row = {k: report[k] for k in ("home_error_mm", "decision")}
        row.update(phase_decision=phase["decision"], pair=phase["pair"])
        for leg in ("out", "back"):
            row[leg] = {
                k: report[leg][k]
                for k in (
                    *score.LIMITS,
                    "wheel_n",
                    "odom_n",
                    "wheel_peak_rpm",
                    "vx_peak_mm_s",
                )
            }
            row[leg]["errors"] = phase[leg]["errors"]
            if "tick_measured_rpm_milli" in real:
                row[leg]["lowpass_rmse_rpm"] = lowpass(real, sim, leg)
            for side in ("real", "sim"):
                row[leg][side] = {
                    k: v for k, v in phase[leg][side].items() if np.ndim(v) == 0
                }
        result[m] = row
    save(root / "summary.json", result)
    print(json.dumps(score.clean(result), ensure_ascii=False))


def grid(run, root, ks, ss, synthetic=False):
    xs = [[k, s, 1.0, 1.0] for k in ks for s in ss]
    if synthetic:
        xs.insert(0, [*TARGET[:2], 1.0, 1.0])
    batch(run, root, np.tile(xs, (3, 1)))


def grouped(root, target, leg="out", skip=0):
    rows = samples(root, target, leg)
    xs = np.load(root / "x.npy")
    result = []
    for x in xs[skip : len(xs) // 3]:
        vals = [l for l, v, _ in rows if np.array_equal(x, v)]
        if len(vals) == 3 and np.isfinite(vals).all():
            result.append((np.mean(vals), x, 0))
    return sorted(result, key=lambda r: r[0])


def reduced(run, root):
    grid(run, root, [0.85, 1.1, 1.3, 1.5, 1.8], [0.5, 1.25, 2.0], True)
    target = features(root / "lane_000/run.npz")
    rows = grouped(root, target, skip=1)
    summary(rows)
    print(rows)


def lowpass(real, sim, leg):
    """Diagnostic only. Reject discontinuous tick streams instead of filling gaps."""
    _, (d, w, *_) = score.leg(real, leg)
    _, (ts, ws, *_) = score.leg(sim, leg)
    t = real["tick_t"]
    idx = np.searchsorted(t, d - 1e-6)
    if idx[-1] >= len(t) or np.max(abs(t[idx] - d)) > 1e-6:
        return None
    sl = slice(idx[0], idx[-1] + 1)
    dt = np.diff(t[sl])
    if dt.min() <= 0 or dt.max() > 0.008:
        return None
    y = real["tick_measured_rpm_milli"][sl] * [0.001, -0.001, -0.001]
    if np.max(abs(y[idx - idx[0]] - w)) > 0.001:
        return None
    spectrum = np.fft.rfft(y, axis=0)
    spectrum[np.fft.rfftfreq(len(y), dt.mean()) >= 0.5 / np.mean(np.diff(d))] = 0
    filtered = np.fft.irfft(spectrum, n=len(y), axis=0)[idx - idx[0]]
    pred = np.column_stack([score.sample(ts, x, d) for x in ws.T])
    return score.rms(pred - filtered)


def profile(run, roots, leg="out"):
    target = features(run, leg)
    rows = [row for root in roots for row in grouped(root, target, leg)]
    rows.sort(key=lambda r: r[0])
    x, lo, hi = summary(rows)
    curves = {}
    for j, name in enumerate("ksbt"):
        values = np.unique([v[j] for _, v, _ in rows])
        if len(values) > 1:
            curves[name] = [
                [z, min(l for l, v, _ in rows if v[j] == z)] for z in values
            ]
    return {
        "leg": leg,
        "best": x,
        "loss": rows[0][0],
        "lo": lo,
        "hi": hi,
        "profiles": curves,
    }


def freeze(fit, path):
    x = fit["best"]
    pars = candidate(x)
    bounds = [candidate(fit[k])["parameters"] for k in ("lo", "hi")]
    for key, value in pars["parameters"].items():
        unit = (
            "Nm"
            if "_nm" in key
            else "Nm s/rad"
            if "viscous" in key
            else "ms"
            if key == "lag_ms"
            else "1"
        )
        status = "prior"
        evidence = "float_prior or fixed scale / delay"
        if key.startswith(("drive_static", "drive_kinetic")):
            deps = [0]
            if "static" in key and key[-1] != "3":
                deps.append(1)
            status = (
                "fitted"
                if all(
                    (fit["hi"][i] - fit["lo"][i]) < 0.5 * (HIGH[i] - LOW[i])
                    for i in deps
                )
                else "unidentifiable"
            )
            evidence = "045244 out, conditional on fixed multipliers; see profiles"
        pars["parameters"][key] = {
            "value": value,
            "lo": bounds[0][key],
            "hi": bounds[1][key],
            "unit": unit,
            "status": status,
            "evidence": evidence,
        }
    pars.update(
        model="lab",
        version="straight-v1",
        base="64673ff",
        fit=fit,
        training="20261220-045244 out, short open, seed 4",
        scope="V3 straight 30 rpm, stowed rollers; exploratory only. No turning, braking prediction, safety or controller qualification.",
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    save(path, pars)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("-o", type=Path, required=True)
    parser.add_argument(
        "--model",
        type=Path,
        default=Path(__file__).with_name("models") / "straight-v1/params.json",
    )
    args = parser.parse_args()
    validate(args.run, args.o, args.model)


def search(run, root):
    """Cartesian profile, rotating both axes through three distinct lane positions."""
    ks = [0.8, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.8]
    ss = [0.5, 0.65, 0.8, 0.95, 1.1, 1.25, 1.55, 2.0]
    for i in range(4):
        grid(run, root / f"train{i}", ks[i % 2 :: 2], ss[i // 2 :: 2])
