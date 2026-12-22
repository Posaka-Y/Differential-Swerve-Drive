"""Closed-loop replay initialized from one measured snapshot per stop."""

import json
import tempfile
from pathlib import Path

import numpy as np

from simulation.drive_hold.compare import ROOT, build, repeated

HERE = Path(__file__).resolve().parent
VARIANTS = {
    "A": [],
    "D": ["-DDSD_SIL_HOLD=1"],
    "E": ["-DDSD_SIL_HOLD=2"],
    "F": ["-DDSD_SIL_HOLD=3"],
}


def compile_all(path):
    return build(path, variants_config=VARIANTS, loop=HERE / "loop.c")


def parameters(unit):
    # A reconstruction hypothesis. Same starting parameters for all holds
    # of a given unit. No time or event-triggered change to the friction law.
    if unit == 3:
        return [680, 260, 0, -70, 0, 0, 0, 0, 0.8, 1.5, 0.25, 100, 10]
    return [690, 690, 0, 0, 0.284, 0, 0, 0, 0.8, 1.5, 0.25, 100, 10]


def simulate(libs, case, p, noise, *, timed_load=(0, 0, 0, 0)):
    obs = np.array(
        [
            case["target_deg"],
            case["steer_deg"],
            case["steer_i"],
            case["drive_i"],
            *case["angle"],
            *case["cmd"],
        ],
        dtype=float,
    )
    if obs.shape != (8,) or len(p) != 13 or noise.shape != (case["remaining_ms"],):
        raise ValueError("shape")
    runs = {}
    for key, fn in libs.items():
        y = np.empty((len(noise), 23))
        rc = fn(case["unit"], len(y), obs, np.array([*p, *timed_load], dtype=float), noise, y)
        if rc or not np.isfinite(y).all():
            raise ValueError((case["trial"], case["unit"], case["hold"], key, rc))
        runs[key] = y
    if not np.array_equal(runs.pop("stock"), runs["A"]):
        raise AssertionError("default changed")
    for key, y in runs.items():
        if not np.array_equal(y[:199], runs["A"][:199]):
            raise AssertionError("unexpected intervention before dwell")
    return runs


def metrics(y):
    v = y[:, 0]
    w = np.flatnonzero(abs(v) >= 3)
    groups = [g for g in np.split(w, np.flatnonzero(np.diff(w) > 1) + 1) if len(g) >= 3]
    return {
        "onset": int(groups[0][0]) if groups else None,
        "direction": int(np.sign(v[groups[0][0]])) if groups else 0,
        "side": int(np.argmax(abs(y[groups[0][-1], 4:6])) + 1) if groups else None,
        "streak": len(groups[0]) if groups else 0,
        "peak": float(max(abs(v))),
        "true_peak": float(max(abs(y[:, 9]))),
        "max_angle_deg": float(max(abs(y[:, 1]))),
        "slip_deg": float(np.max(abs(y[:, 4:6]))),
        "rms": float(np.sqrt(np.mean(y[:, 2:4] ** 2))),
        "sat": int(y[:, 11].sum()),
        "active": int(y[:, 8].sum()),
        "guard": int(y[:, 10].sum()),
    }


def key(case):
    return f"{case['trial'][21:27]}-{case['unit']}-{case['hold']}"


def scenario(case, label):
    p = parameters(case["unit"])
    margin = 1.05
    sigma = 0.0
    if label == "fixed":
        margin = 0
    elif label == "flat":
        p[0:6] = [680, 680, 0, 0, 0, 0]
    elif label == "margin15":
        margin = 1.15
    elif label == "margin25":
        margin = 1.25
    elif label == "inertia":
        p[9] = 2.5
    elif label == "drag":
        p[10] = 0.4
    elif label == "lag":
        p[12] = 3
    elif label == "stiff":
        p[11] = 250
    elif label == "fast":
        p[8] = 0.4
    elif label == "slow":
        p[8] = 1.6
    elif label == "noise":
        sigma = 0.016
    elif label == "phase":
        p[5] = np.pi / 2
    elif label != "nominal" and not label.startswith("load"):
        raise ValueError(label)
    # Condition on observed initial balance only. No trajectory or label after t0.
    for j in range(2):
        gain = 1 + p[4] * np.cos(case["angle"][j] * np.pi / 2048 + p[5])
        p[j] = max(p[j], margin * abs(case["cmd"][j] + p[j + 2]) / gain)
    if label.startswith("load"):
        p[6] = (-1 if "minus" in label else 1) * 300
        if "known" in label:
            p[7] = -p[6]
    return p, sigma


SCENARIOS = [
    "nominal",
    "fixed",
    "flat",
    "margin15",
    "margin25",
    "inertia",
    "drag",
    "lag",
    "stiff",
    "fast",
    "slow",
    "noise",
    "phase",
    "load_plus",
    "load_minus",
    "load_plus_known",
    "load_minus_known",
]


def summarize(rows):
    scores = {}
    for name in VARIANTS:
        all_cases = [row[name] for row in rows]
        events = [m["onset"] is not None for m in all_cases]
        base = [row["A"]["onset"] is not None for row in rows]
        scores[name] = {
            "events": sum(events),
            "early": sum(
                m["onset"] is not None and m["onset"] < 199 for m in all_cases
            ),
            "hits": sum(e and row["actual"] for e, row in zip(events, rows)),
            "added": sum(e and not a for e, a in zip(events, base)),
            "removed": sum(a and not e for e, a in zip(events, base)),
            "intervened": sum(m["active"] > 0 for m in all_cases),
            "sat_ticks": sum(m["sat"] for m in all_cases),
            "guard_ticks": sum(m["guard"] for m in all_cases),
            "mean_rms": float(np.mean([m["rms"] for m in all_cases])),
            "worst_steer_deg": max(m["max_angle_deg"] for m in all_cases),
            "worst_slip_deg": max(m["slip_deg"] for m in all_cases),
            "worst_wheel_rpm": max(m["peak"] for m in all_cases),
        }
    return scores


def experiment(libs, cases):
    report = {}
    for label in SCENARIOS:
        rows = []
        for x in cases:
            p, sigma = scenario(x, label)
            noise = np.random.default_rng(x["ms"]).normal(0, sigma, x["remaining_ms"])
            traces = simulate(libs, x, p, noise)
            # Labels enter only here, after running all variants.
            rows.append(
                {
                    "id": key(x),
                    "actual": x["event_ms"] is not None,
                    **{k: metrics(v) for k, v in traces.items()},
                }
            )
        report[label] = {"summary": summarize(rows)}
        if label == "nominal":
            report[label]["cases"] = rows
        else:
            report[label]["events"] = {
                k: [r["id"] for r in rows if r[k]["onset"] is not None]
                for k in VARIANTS
            }
    return report


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path)
    opts = parser.parse_args()
    cases = json.loads(opts.snapshots.read_text())
    if len(cases) != 60 or len(set(map(key, cases))) != 60:
        raise ValueError("expected 60 unique holds")
    dest = ROOT / "firmware/build"
    dest.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        report = experiment(compile_all(Path(tmp)), cases)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        report["restart"] = repeated(build(Path(tmp), variants_config=VARIANTS))
    print(json.dumps(report, allow_nan=False))
