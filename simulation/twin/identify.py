"""Batch CMA-ES for V3 cross cycles. See twin-lab-3.md for assumptions."""

import argparse
import csv
import hashlib
import json
import time
from pathlib import Path

import numpy as np

from . import replay, score


def save(path, obj):
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(obj, allow_nan=False, indent=2, default=lambda x: x.tolist()) + "\n"
    )
    temp.replace(path)


def load(path):
    with np.load(path) as f:
        return dict(f)


def sil(run, candidates, out):
    """In-memory version of evaluate. Scale factors act before conversion to raw."""
    a = load(run)
    meta = json.loads(run.with_suffix(".json").read_text())
    lib = replay.library(replay.ROOT / "tmp/host/sil/libtwin_replay.so")
    defaults = replay.DEFAULTS.copy()
    del defaults["gyro_bias"]
    sensors = run.with_name("sensors.json")
    if sensors.exists():
        defaults.update(replay.sensor_parameters(sensors))
    for candidate in candidates:
        p = defaults | candidate
        k = p.pop("torque_scale", 1.0)
        b = p.pop("viscosity_scale", p["friction_scale"])
        if p.keys() != defaults.keys():
            raise ValueError(f"unknown SIL parameters {p.keys() - defaults.keys()}")
        if k <= 0 or p["inertia_scale"] <= 0 or b < 0 or p["friction_scale"] < 0:
            yield None
            continue
        p["inertia_scale"] /= k
        for name in replay.LIFTED:
            if name.endswith("_viscosity"):
                p[name] *= b / k
            elif name.endswith("_friction"):
                p[name] *= p["friction_scale"] / k
        p["friction_scale"] = 1.0
        try:
            yield replay.simulate(a, meta, lib, p, False, 4)
        except (RuntimeError, FloatingPointError):
            yield None


def cma(mean, size, generations, rng, objective):
    """Positive rank-mu and rank-one CMA with cumulative step-size adaptation."""
    n = len(mean)
    mu = size // 2
    w = np.log((size / 2 + 0.5) / np.arange(1, mu + 1))
    w /= w.sum()
    eff = 1 / (w @ w)
    cc = 4 / (n + 4)
    cs = (eff + 2) / (n + eff + 5)
    damping = 1 + cs + 2 * max(0, np.sqrt((eff - 1) / (n + 1)) - 1)
    c1 = 2 / ((n + 1.3) ** 2 + eff)
    cm = min(1 - c1, 2 * (eff - 2 + 1 / eff) / ((n + 2) ** 2 + eff))
    expected = np.sqrt(n) * (1 - 1 / (4 * n) + 1 / (21 * n * n))
    cov = np.eye(n)
    ps = pc = np.zeros(n)
    sigma = 0.25
    best = (np.inf, mean)
    for g in range(generations):
        eig, v = np.linalg.eigh(cov)
        d = np.sqrt(np.maximum(eig, 1e-14))
        raw = mean + sigma * (rng.normal(size=(size, n)) * d) @ v.T
        x = 1 - abs(raw % 2 - 1)
        loss = objective(x)
        ids = np.argsort(loss, kind="stable")[:mu]
        if loss[ids[0]] < best[0]:
            best = loss[ids[0]], x[ids[0]]
        if not np.isfinite(loss[ids[-1]]):
            sigma *= 0.8
            continue
        y = (x[ids] - mean) / sigma
        step = w @ y
        mean = w @ x[ids]
        ps = (1 - cs) * ps + np.sqrt(cs * (2 - cs) * eff) * v @ ((v.T @ step) / d)
        length = np.linalg.norm(ps) / expected
        h = length < (1.4 + 2 / (n + 1)) * np.sqrt(1 - (1 - cs) ** (2 * g + 2))
        pc = (1 - cc) * pc + h * np.sqrt(cc * (2 - cc) * eff) * step
        cov = (1 - c1 - cm) * cov + c1 * np.outer(pc, pc) + cm * (y.T * w) @ y
        sigma *= np.exp(cs / damping * (length - 1))
    return best


def interpolate(t, data, q):
    return np.column_stack([score.sample(t, x, q) for x in data.reshape(len(t), -1).T])


class Observations:
    """Fixed real support. Never drop hard samples depending on the candidate."""

    def __init__(self, a, cfg):
        self.leg, (self.t, self.w, self.o, self.v) = score.leg(a, "out")
        cmd = a["cmd_t"]
        ids = np.flatnonzero(a["phase"] == "out")
        start, end = cmd[ids[0]], cmd[ids[-1] + 1]
        od = a["odom_t"]
        self.rest = od[(od >= end + 0.6) & (od < end + 1)]
        self.target = [
            self.w,
            self.v,
            score.sample(od, a["odom_twist"][:, 0] * 1000, self.rest),
        ]
        self.limits = [
            score.LIMITS[k] for k in ("wheel_rmse_rpm", "vx_rmse_mm_s", "vx_rmse_mm_s")
        ]
        self.current = False
        self.floor = None
        self.signal = cfg.get("current_signal", "current")
        if self.signal not in ("current", "current_cmd_raw"):
            raise ValueError("invalid current signal")

        def noise(t, y, minimum):
            z = y[(t > start - 2.5) & (t < start - 0.1)]
            z = z.reshape(len(z), -1) if len(z) else np.empty((0, 1))
            z = z[:, np.isfinite(z).sum(axis=0) > 1]
            return (
                max(minimum, float(np.sqrt(np.nanmean(np.nanvar(z, axis=0)))))
                if z.size
                else minimum
            )

        vx = noise(od, a["odom_twist"][:, 0] * 1000, 0.1)
        self.sigma = [noise(a["drive_t"], a["wheel_rad_s"] * replay.RPM, 0.1), vx, vx]
        if "current" in a:
            i = a["current"]
            measured = i[(a["drive_t"] >= start) & (a["drive_t"] < end)]
            if np.any(np.isfinite(measured) & (measured != 0)):
                self.current = True
                self.target.append(measured.reshape(len(self.t), 6))
                self.sigma.append(noise(a["drive_t"], i, 1.0))
                self.limits.append(cfg["current_scale_raw"])
        if cfg.get("truth"):
            truth = load(Path(cfg["truth"]))
            t = truth["t"]
            cruise = (t >= start + 1) & (t < end - 1)
            self.floor = t[cruise]
            self.target.append(truth["twist"][cruise, 0] * 1000)
            self.sigma.append(noise(t, truth["twist"][:, 0] * 1000, 0.1))
            self.limits.append(self.limits[1])
        self.masks = [np.isfinite(y) for y in self.target]
        if (
            not all(m.any() for m in self.masks)
            or not self.masks[0].any(axis=0).all()
            or min(self.limits) <= 0
        ):
            raise ValueError("missing outbound support or invalid scale")
        self.events = cfg.get("include_lag", True)

    def residual(self, sim):
        s, (t, w, o, v) = score.leg(sim, "out")
        od = sim["odom_t"]
        pred = [
            interpolate(t, w, self.t),
            score.sample(o, v, self.o),
            score.sample(od, sim["odom_twist"][:, 0] * 1000, self.rest),
        ]
        if self.current:
            pred.append(interpolate(sim["drive_t"], sim[self.signal], self.t))
        if self.floor is not None:
            # Secant over the same 700 ms span as the smoothed LiDAR estimate.
            x = score.position(sim, "floor_pose")
            pred.append(
                (
                    score.sample(od, x, self.floor + 0.35)
                    - score.sample(od, x, self.floor - 0.35)
                )
                / 0.7
            )
        waves = [(x - y)[m] for x, y, m in zip(pred, self.target, self.masks)]
        errors = [score.rms(r) / lim for r, lim in zip(waves, self.limits)]
        errors += [
            (s[k] - self.leg[k]) / score.LIMITS[limit]
            for k, limit in [("lag_ms", "lag_error_ms"), ("stop_mm", "stop_error_mm")]
        ]
        if not np.isfinite(errors).all() or not all(
            np.isfinite(r).all() for r in waves
        ):
            return None
        loss = np.sum(np.square(errors)) - (0 if self.events else errors[-2] ** 2)
        return loss, max(abs(np.array(errors)[[0, 1, -2, -1]])), waves


class Search:
    def __init__(self, run, cfg, out, backend, deadline):
        self.run, self.cfg, self.out = run, cfg, out
        self.backend, self.deadline = backend, deadline
        self.obs = Observations(load(run), cfg)
        self.spec = cfg["parameters"]
        self.names = [k for k, p in self.spec.items() if not p.get("fixed")]
        self.size = cfg.get("population", 48)
        self.rng = np.random.default_rng(cfg.get("seed", 4))
        self.index = 0
        if self.size < 4 or cfg.get("starts", 3) < 2 or cfg.get("generations", 20) < 1:
            raise ValueError("need population>=4, starts>=2, generations>=1")
        for k in self.names:
            p = self.spec[k]
            if (
                not p["lo"] <= p["value"] <= p["hi"]
                or p["lo"] == p["hi"]
                or p.get("scale", "linear") not in ("log", "linear")
                or (p.get("scale") == "log" and p["lo"] <= 0)
            ):
                raise ValueError(k)

    def decode(self, x):
        values = {k: p["value"] for k, p in self.spec.items()}
        for k, u in zip(self.names, x):
            p = self.spec[k]
            lo, hi = p["lo"], p["hi"]
            values[k] = float(
                lo * (hi / lo) ** u if p.get("scale") == "log" else lo + (hi - lo) * u
            )
        return values

    def simulate(self, candidates, folder):
        folder.mkdir(parents=True, exist_ok=True)
        for s in self.backend(self.run, candidates, folder):
            yield load(Path(s)) if isinstance(s, (Path, str)) else s

    def batch(self, x):
        rows = []
        for offset in range(0, len(x), self.size):
            candidates = [self.decode(u) for u in x[offset : offset + self.size]]
            path = self.out / f"batch-{self.index:06}.json"
            self.index += 1
            if path.exists():
                old = json.loads(path.read_text())
                if candidates != old["candidates"]:
                    raise ValueError("resume order changed")
                rows.extend(old["rows"])
                continue
            if time.monotonic() >= self.deadline:
                raise TimeoutError
            results = []
            for sim in self.simulate(candidates, path.with_suffix("")):
                r = self.obs.residual(sim) if sim is not None else None
                results.append(
                    None if r is None else (r[0], r[1], [y.tolist() for y in r[2]])
                )
            if len(results) != len(candidates):
                raise ValueError("backend returned wrong lane count")
            save(
                path,
                {
                    "candidates": candidates,
                    "rng": self.rng.bit_generator.state,
                    "rows": results,
                },
            )
            rows.extend(results)
        return rows

    def objective(self, x):
        return np.array([r[0] if r else np.inf for r in self.batch(x)])

    def fit(self):
        n = len(self.names)
        if not n:
            return [(self.objective([[]])[0], np.empty(0))]
        return [
            cma(
                self.rng.uniform(0.15, 0.85, n),
                self.size,
                self.cfg.get("generations", 20),
                self.rng,
                self.objective,
            )
            for _ in range(self.cfg.get("starts", 3))
        ]

    def diagnose(self, fits):
        loss, x = min(fits, key=lambda pair: pair[0])
        if not np.isfinite(loss):
            hint = (
                f" Check simulated {self.obs.signal} and current support."
                if self.obs.current
                else ""
            )
            raise ValueError("no viable candidate." + hint)
        n = len(x)
        params = {
            k: {
                "value": p["value"],
                "lo": p.get("lo", p["value"]),
                "hi": p.get("hi", p["value"]),
                "unit": p["unit"],
                "status": "prior",
                "evidence": "fixed",
            }
            for k, p in self.spec.items()
        }
        report = {
            "loss": loss,
            "candidate": self.decode(x),
            "starts": [
                {"loss": l if np.isfinite(l) else None, "values": self.decode(u)}
                for l, u in fits
            ],
            "current_signal": self.obs.signal if self.obs.current else None,
        }
        if not n:
            return params, report
        lanes = self.batch([x] * min(4, self.size))
        if None in lanes:
            raise ValueError("failed repeat lane")
        sigma = np.hypot(
            self.obs.sigma,
            [
                np.sqrt(np.mean(np.var(y, axis=0, ddof=1)))
                for y in zip(*(r[2] for r in lanes))
            ],
        )

        def whiten(row):
            return np.concatenate([np.asarray(y) / s for y, s in zip(row[2], sigma)])

        center = np.mean([whiten(r) for r in lanes], axis=0)
        plus, minus = (
            np.minimum(1, x + 0.02 * np.eye(n)),
            np.maximum(0, x - 0.02 * np.eye(n)),
        )
        probes = self.batch(np.vstack([plus, minus]))
        valid = None not in probes
        jac = np.zeros((len(center), n))
        if valid:
            for j in range(n):
                jac[:, j] = (whiten(probes[j]) - whiten(probes[n + j])) / (
                    plus[j, j] - minus[j, j]
                )
        _, s, vt = np.linalg.svd(jac, full_matrices=False)
        weak = np.linalg.norm(vt[s <= max(1, s[0] * 0.001)], axis=0)
        spread = np.ptp([u for _, u in fits], axis=0)
        report.update(sigma=sigma, singular_values=s)
        scale = {"inertia_scale", "friction_scale", "torque_scale"}
        if "viscosity_scale" in self.spec:
            scale.add("viscosity_scale")
        symmetric = self.cfg["backend"] == "sil" and scale.issubset(self.names)
        for j, k in enumerate(self.names):
            delta = []
            for shift in (-0.1, 0.1):
                if not 0 < x[j] + shift < 1:
                    delta.append(None)
                    continue
                free = np.arange(n) != j
                trial = x.copy()
                trial[j] += shift

                def profile(z, trial=trial, free=free):
                    points = np.tile(trial, (len(z), 1))
                    points[:, free] = z
                    return np.array(
                        [
                            np.sum(whiten(r) ** 2) if r else np.inf
                            for r in self.batch(points)
                        ]
                    )

                best = profile([x[free]])[0]
                # Along the exact SIL scale orbit the compensating point is known.
                if symmetric and k in scale:
                    values = self.decode(x)
                    factor = self.decode(trial)[k] / values[k]
                    orbit = x.copy()
                    for i, name in enumerate(self.names):
                        if name in scale:
                            p = self.spec[name]
                            lo, hi = p["lo"], p["hi"]
                            value = values[name] * factor
                            orbit[i] = (
                                np.log(value / lo) / np.log(hi / lo)
                                if p.get("scale") == "log"
                                else (value - lo) / (hi - lo)
                            )
                    if np.all((orbit >= 0) & (orbit <= 1)):
                        best = min(best, profile([orbit[free]])[0])
                if n > 1:
                    start = (
                        x[free]
                        - np.linalg.lstsq(
                            jac[:, free], center + jac[:, j] * shift, rcond=0.001
                        )[0]
                    )
                    start = np.clip(start, 0, 1)
                    best = min(
                        best,
                        profile([start])[0],
                        cma(
                            start,
                            self.size,
                            self.cfg.get("profile_generations", 5),
                            self.rng,
                            profile,
                        )[0],
                    )
                delta.append(best - center @ center if np.isfinite(best) else None)
            evidence = {
                "delta_chi2": delta,
                "weak": weak[j],
                "spread": spread[j],
                "symmetry": symmetric and k in scale,
                "outbound_max": max(r[1] for r in lanes),
            }
            ok = (
                valid
                and all(np.isfinite(l) for l, _ in fits)
                and evidence["outbound_max"] <= 1
                and not evidence["symmetry"]
                and weak[j] <= 0.1
                and spread[j] <= 0.1
                and all(d is not None and d > 3.84 for d in delta)
            )
            params[k].update(
                status="fitted" if ok else "unidentifiable", evidence=evidence
            )
            if ok:
                params[k]["value"] = report["candidate"][k]
        return params, report


def identify(run, cfg, out, seconds=np.inf, backend=None):
    deadline = time.monotonic() + seconds
    if backend is None:
        if cfg["backend"] == "lab":
            from .lab import evaluate as backend
        elif cfg["backend"] == "sil":
            backend = sil
        else:
            raise ValueError("unknown backend")
    out.mkdir(parents=True, exist_ok=True)
    inputs = [run, run.with_suffix(".json"), run.with_name("sensors.json")]
    if cfg.get("truth"):
        inputs.append(Path(cfg["truth"]))
    fingerprint = {
        "config": cfg,
        "sha256": [
            hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs if p.exists()
        ],
    }
    manifest = out / "manifest.json"
    if manifest.exists() and json.dumps(json.loads(manifest.read_text())) != json.dumps(
        fingerprint
    ):
        raise ValueError("different data/config, choose a new output directory")
    save(manifest, fingerprint)
    searches = {}
    rows = []
    for i, (name, spec) in enumerate(cfg.get("models", {"default": {}}).items()):
        folder = out / f"model-{i}"
        folder.mkdir(exist_ok=True)
        model = dict(cfg, parameters=cfg.get("parameters", {}) | spec)
        search = Search(run, model, folder, backend, deadline)
        searches[name] = search
        frozen = folder / "fit.json"
        if not frozen.exists():
            params, report = search.diagnose(search.fit())
            save(
                frozen,
                dict(name=name, model=cfg["backend"], parameters=params, **report),
            )
        fit = json.loads(frozen.read_text())
        rows.append(
            {
                "name": name,
                "free": len(search.names),
                "loss": fit["loss"],
                "candidate": fit["candidate"],
            }
        )
    winner = min(rows, key=lambda r: (r["loss"], r["free"]))["name"]
    save(out / "selection.json", {"selected": winner, "models": rows})
    for row in rows:
        search = searches[row["name"]]
        path = search.out / "score.json"
        if not path.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError
            sim = next(search.simulate([row["candidate"]], search.out / "validation"))
            summary = (
                score.compare(load(run), sim)[0]
                if sim is not None
                else {"decision": "再生失敗"}
            )
            save(path, score.clean(summary))
        result = json.loads(path.read_text())
        row.update({k: result.get(k) for k in ("decision", "back", "home_error_mm")})
    chosen = json.loads((searches[winner].out / "fit.json").read_text())
    save(out / "params.json", {k: chosen[k] for k in ("model", "parameters")})
    save(out / "comparison.json", {"selected": winner, "models": rows})
    with (out / "comparison.csv").open("w", newline="") as fp:
        table = csv.writer(fp)
        table.writerow(
            [
                "model",
                "selected",
                "free",
                "out_loss",
                *("back_" + k for k in score.LIMITS),
                "home_error_mm",
                "decision",
            ]
        )
        for row in rows:
            table.writerow(
                [
                    row["name"],
                    row["name"] == winner,
                    row["free"],
                    row["loss"],
                    *((row["back"] or {}).get(k) for k in score.LIMITS),
                    row["home_error_mm"],
                    row["decision"],
                ]
            )
    return chosen


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run", type=Path)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("-o", type=Path, required=True)
    ap.add_argument("--seconds", type=float, default=3600)
    args = ap.parse_args()
    try:
        result = identify(
            args.run, json.loads(args.config.read_text()), args.o, args.seconds
        )
    except TimeoutError:
        ap.exit(2, "Time budget exhausted. Repeat with the same output to resume.\n")
    print(result["name"], result["loss"], args.o / "comparison.json")


if __name__ == "__main__":
    main()
