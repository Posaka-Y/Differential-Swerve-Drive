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


def effective_samples(y, mask):
    """Pool autocorrelation within channels, counting simultaneous sensors once."""
    z = np.zeros(mask.shape)
    z[mask] = y
    z = z.reshape(len(mask), -1)
    valid = mask.reshape(z.shape)
    frames = valid.any(axis=1).sum()
    # Keep bias in the second moment. A persistent offset is one observation.
    energy = np.sum(z * z)
    tau = 1.0
    if energy:
        for lag in range(1, len(z)):
            rho = np.sum(z[:-lag] * z[lag:]) / energy
            if rho <= 0:
                break
            tau += 2 * rho
    # At most one independent observation per five successive frames.
    return max(1.0, frames / max(tau, 5.0))


class Search:
    def __init__(self, run, cfg, out, backend, deadline):
        self.run, self.cfg, self.out = run, cfg, out
        self.backend, self.deadline = backend, deadline
        self.phase = cfg.get("loss", "legacy") == "phase"
        if cfg.get("loss", "legacy") not in ("legacy", "phase"):
            raise ValueError("unknown loss")
        self.replicates = cfg.get("lanes_per_candidate", 1)
        if (
            not isinstance(self.replicates, int)
            or self.replicates < 1
            or (not self.phase and self.replicates != 1)
        ):
            raise ValueError(
                "multiple lanes require phase loss and positive integer count"
            )
        if self.phase:
            self.target = score.features(load(run), "out")
            self.keys = cfg.get("features", list(score.PHASE_LIMITS))
            if not self.keys or not set(self.keys) <= score.PHASE_LIMITS.keys():
                raise ValueError("invalid phase features")
            if any(not np.isfinite(self.target[k]).all() for k in self.keys):
                raise ValueError("missing outbound phase features")
        else:
            self.obs = Observations(load(run), cfg)
        self.spec = cfg["parameters"]
        self.names = [k for k, p in self.spec.items() if not p.get("fixed")]
        self.size = cfg.get("population", 48)
        if cfg.get("backend") == "lab" and self.size * self.replicates > 48:
            raise ValueError("population times lanes_per_candidate exceeds 48")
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
            expanded = [p.copy() for p in candidates for _ in range(self.replicates)]
            sims = self.simulate(expanded, path.with_suffix(""))
            if self.phase:
                lanes = [
                    score.features(a, "out") if a is not None else None for a in sims
                ]
                if len(lanes) != len(expanded):
                    raise ValueError("backend returned wrong lane count")
                for i in range(0, len(lanes), self.replicates):
                    group = lanes[i : i + self.replicates]
                    if None in group:
                        results.append(None)
                        continue
                    terms = score.distribution_loss(self.target, group, self.keys)
                    loss = sum(terms.values())
                    results.append((loss, terms) if np.isfinite(loss) else None)
            else:
                for sim in sims:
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
                if not self.phase and self.obs.current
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
        }
        if self.phase:
            # A distance between ensembles has no legacy chi-square calibration.
            report.update(features=self.keys, lanes_per_candidate=self.replicates)
            for k in self.names:
                params[k].update(status="unidentifiable", evidence="phase ranking only")
            return params, report
        report["current_signal"] = self.obs.signal if self.obs.current else None
        if not n:
            return params, report
        lanes = self.batch([x] * min(4, self.size))
        if None in lanes:
            raise ValueError("failed repeat lane")
        noise = np.hypot(
            self.obs.sigma,
            [
                np.sqrt(np.mean(np.var(y, axis=0, ddof=1)))
                for y in zip(*(r[2] for r in lanes))
            ],
        )
        residual = [np.mean(y, axis=0) for y in zip(*(r[2] for r in lanes))]
        sigma = np.hypot(noise, [score.rms(y) for y in residual])
        effective = np.array(
            [effective_samples(y, m) for y, m in zip(residual, self.obs.masks)]
        )
        weights = np.sqrt(effective / [len(y) for y in residual]) / sigma

        def whiten(row):
            return np.concatenate([np.asarray(y) * w for y, w in zip(row[2], weights)])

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
        # Verify weak modes by actual joint displacement. The finite-difference
        # Jacobian alone can be full rank on a quantized curved valley.
        weak_vectors = list(vt[s <= max(1, s[0] * 0.001)])
        raw = np.array([self.decode(x)[k] for k in self.names])
        direction = np.array(
            [
                1 / np.log(self.spec[k]["hi"] / self.spec[k]["lo"])
                if self.spec[k].get("scale") == "log"
                else raw[i] / (self.spec[k]["hi"] - self.spec[k]["lo"])
                for i, k in enumerate(self.names)
            ]
        )
        if np.linalg.norm(direction):
            candidates = [
                self.rescale(x, np.exp(d / max(abs(direction)))) for d in (-0.06, 0.06)
            ]
            feasible = [p for p in candidates if p is not None]
            if feasible and all(
                r is not None and np.linalg.norm(whiten(r) - center) ** 2 <= 3.84
                for r in self.batch(feasible)
            ):
                weak_vectors.append(direction / np.linalg.norm(direction))
        weak = np.linalg.norm(weak_vectors, axis=0) if weak_vectors else np.zeros(n)
        spread = np.ptp([u for _, u in fits], axis=0)
        report.update(
            sigma=sigma, noise=noise, effective_samples=effective, singular_values=s
        )
        profiles = self.profiles(x, jac, center, whiten)
        better = any(
            d is not None and d < -1e-8 for curve in profiles for _, d in curve
        )
        for j, k in enumerate(self.names):
            curves = profiles[2 * j : 2 * j + 2]
            closed = [
                any(d is not None and d > 3.84 for _, d in curve) for curve in curves
            ]
            delta = [curve[0][1] for curve in curves]
            evidence = {
                "delta_chi2": delta,
                "weak": weak[j],
                "spread": spread[j],
                "outbound_max": max(r[1] for r in lanes),
                "better_profile": better,
                "bounds": [self.spec[k]["lo"], self.spec[k]["hi"]],
                "profile": curves,
            }
            ok = (
                valid
                and all(np.isfinite(l) for l, _ in fits)
                and evidence["outbound_max"] <= 1
                and not better
                and weak[j] <= 0.1
                and spread[j] <= 0.1
                and all(d is not None and d > 3.84 for d in delta)
            )
            if better or not valid or weak[j] > 0.1:
                closed = [False, False]
            evidence["open"] = [not c for c in closed]
            for side, field in enumerate(("lo", "hi")):
                if closed[side]:
                    params[k][field] = min(
                        (u for u, d in curves[side] if d is not None and d > 3.84),
                        key=lambda u: abs(u - raw[j]),
                    )
            params[k].update(
                status="fitted" if ok else "unidentifiable", evidence=evidence
            )
            if ok:
                params[k]["value"] = report["candidate"][k]
        report["batches"] = self.index
        return params, report

    def rescale(self, x, factor):
        """Try a physical dilation, irrespective of names, units and box transform."""
        values = self.decode(x)
        point = x.copy()
        for i, k in enumerate(self.names):
            p = self.spec[k]
            value, lo, hi = values[k] * factor, p["lo"], p["hi"]
            if not lo <= value <= hi:
                return None
            point[i] = (
                np.log(value / lo) / np.log(hi / lo)
                if p.get("scale") == "log"
                else (value - lo) / (hi - lo)
            )
        return point

    def profiles(self, x, jac, center, whiten):
        """Batch both sides of all nuisance fits. Bracket the connected interval."""
        n = len(x)
        curves = [[] for _ in range(2 * n)]
        active = np.arange(2 * n)
        axis = active // 2
        edge = active % 2
        inner = x[axis].copy()
        outer = inner + np.clip(edge - inner, -0.1, 0.1)
        for depth in range(4):
            if not len(active):
                break
            fixed = outer if depth == 0 else (inner + outer) / 2
            points = {}
            for i in active:
                j = axis[i]
                trial = x.copy()
                trial[j] = fixed[i]
                options = [trial]
                if n > 1:
                    free = np.arange(n) != j
                    corrected = trial.copy()
                    corrected[free] -= np.linalg.lstsq(
                        jac[:, free],
                        center + jac[:, j] * (trial[j] - x[j]),
                        rcond=0.001,
                    )[0]
                    options.append(np.clip(corrected, 0, 1))
                    k = self.names[j]
                    old = self.decode(x)[k]
                    if old:
                        scaled = self.rescale(x, self.decode(trial)[k] / old)
                        if scaled is not None:
                            scaled[j] = trial[j]
                            options.append(scaled)
                points[i] = options
            best = {}
            # Damped Gauss-Newton with a secant update along each accepted step.
            local = {}
            for iteration in range(1 + self.cfg.get("profile_generations", 5)):
                if not points:
                    break
                tasks = [(i, p) for i, options in points.items() for p in options]
                rows = self.batch([p for _, p in tasks])
                prev = best.copy()
                for (i, p), row in zip(tasks, rows):
                    if row is None:
                        continue
                    r = whiten(row)
                    cost = r @ r
                    if i not in best or cost < best[i][0]:
                        best[i] = (cost, p, r)
                points = {}
                for i, (cost, p, r) in best.items():
                    if n == 1 or cost - center @ center <= 3.84:
                        continue
                    j = axis[i]
                    free = np.arange(n) != j
                    if i not in local:
                        local[i] = jac[:, free].copy()
                    mat = local[i]
                    if i in prev:
                        last, q, z = prev[i]
                        if last - cost <= 1e-6 * max(1, last):
                            continue
                        step = (p - q)[free]
                        mat += np.outer(r - z - mat @ step, step) / max(
                            step @ step, 1e-15
                        )
                    step = np.linalg.lstsq(mat, r, rcond=0.001)[0]
                    if np.linalg.norm(step) < 1e-5:
                        continue
                    trial = p.copy()
                    trial[free] = np.clip(p[free] - step, 0, 1)
                    points[i] = [trial, (trial + p) / 2]
            remaining = []
            for i in active:
                j = axis[i]
                p = x.copy()
                p[j] = fixed[i]
                d = best[i][0] - center @ center if i in best else None
                curves[i].append((self.decode(p)[self.names[j]], d))
                if d is None or (depth == 0 and d <= 3.84):
                    continue
                if d > 3.84:
                    outer[i] = fixed[i]
                else:
                    inner[i] = fixed[i]
                remaining.append(i)
            active = remaining
        return curves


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
        "version": 2,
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
            sims = search.simulate(
                [row["candidate"]] * search.replicates, search.out / "validation"
            )
            sim = next(sims, None)
            summary = (
                score.compare(load(run), sim)[0]
                if sim is not None
                else {"decision": "再生失敗"}
            )
            if search.phase:
                validation = [
                    score.features(a, "back") if a is not None else None
                    for a in [sim, *sims]
                ]
                if len(validation) != search.replicates:
                    raise ValueError("backend returned wrong validation lane count")
                summary["single_lane_index"] = 0
                summary["back_distribution"] = (
                    score.distribution_loss(
                        score.features(load(run), "back"), validation, search.keys
                    )
                    if None not in validation
                    else None
                )
            save(path, score.clean(summary))
        result = json.loads(path.read_text())
        row.update({k: result.get(k) for k in ("decision", "back", "home_error_mm")})
        row["phase_decision"] = result.get("phase_score", {}).get("decision")
        if search.phase:
            row["back_distribution"] = result.get("back_distribution")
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
                "phase_decision",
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
                    row["phase_decision"],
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
