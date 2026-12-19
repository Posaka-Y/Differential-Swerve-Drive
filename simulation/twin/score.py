"""Same-clock comparison of V3 longitudinal cross cycles."""

import argparse
import itertools
import json
from pathlib import Path

import numpy as np

from .replay import RPM, SPEED

LIMITS = {
    "wheel_rmse_rpm": 4.0,
    "vx_rmse_mm_s": 10.0,
    "lag_error_ms": 60.0,
    "stop_error_mm": 5.0,
}
HOME_LIMIT = 10.0


def rms(x):
    return np.sqrt(np.nanmean(np.square(x))) if np.isfinite(x).any() else np.nan


def ranking(real, sim, repeat=None):
    r, s = np.asarray(real), np.asarray(sim)
    if not (np.isfinite(r).all() and np.isfinite(s).all()):
        return {"status": "欠測"}
    dr, ds = r[:, None] - r, s[:, None] - s
    violation = (dr < 0) != (ds < 0)
    return {
        "n": len(r),
        "indistinguishable_pairs": None
        if repeat is None
        else np.argwhere(np.triu(abs(dr) <= repeat, k=1)).tolist(),
        "srcc": np.corrcoef(r, s)[0, 1] if np.ptp(r) and np.ptp(s) else None,
        "mmrv_rpm": np.max(abs(dr) * violation, axis=1).mean(),
        "real_best_first": np.argsort(-r).tolist(),
        "sim_best_first": np.argsort(-s).tolist(),
        "status": "反復なし・参考値"
        if repeat is None
        else ("区別できない" if np.ptp(r) <= repeat else "反復差を超過"),
    }


def sample(t, x, q):
    """Linear interpolation only across adjacent samples, never across long gaps."""
    if len(t) < 2:
        return np.full_like(q, np.nan, dtype=float)
    y = np.interp(q, t, x, left=np.nan, right=np.nan)
    i = np.clip(np.searchsorted(t, q), 1, len(t) - 1)
    gap = (t[i] - t[i - 1] > 2.5 * np.median(np.diff(t))) & (q != t[i])
    return np.where(gap, np.nan, y)


def position(a, key="odom_pose"):
    t = a["odom_t"]
    start = a["cmd_t"][a["phase"] == "out"][0]
    pose = a[key]
    origin = np.nanmedian(pose[(t >= start - 1) & (t < start)], axis=0)
    return (pose[:, :2] - origin[:2]) @ [np.cos(origin[2]), np.sin(origin[2])] * 1000


def leg(a, name):
    ids = np.flatnonzero(a["phase"] == name)
    cmd = a["cmd_t"]
    start, end = cmd[ids[0]], cmd[ids[-1] + 1]
    direction = 1 if name == "out" else -1

    def window(stream):
        t = a[stream + "_t"]
        return (t >= start) & (t < end)

    def half(t, v):
        hits = np.flatnonzero(direction * v >= SPEED / 2)
        return t[hits[0]] if len(hits) else np.nan

    d, o = window("drive"), window("odom")
    t = a["drive_t"][d]
    wheel = a["wheel_rad_s"][d] * RPM * [1, -1, -1]
    v = a["cmd_twist"][:, 0]
    tracking = wheel - np.interp(t, cmd, v)[:, None] * (30 / SPEED)
    vx = a["odom_twist"][o, 0]
    lag = half(a["odom_t"][o], vx) - half(cmd[ids], v[ids])
    stop = (
        np.diff(sample(a["odom_t"], position(a), np.array([end, end + 1])))[0]
        * direction
    )
    # Use the longest contiguous cruise segment, without padding missing samples.
    ix = np.flatnonzero(
        (t >= start + 1) & (t < end - 1) & np.isfinite(wheel).all(axis=1)
    )
    ix = max(np.split(ix, np.flatnonzero(np.diff(t[ix]) > 0.04) + 1), key=len)
    bands = []
    if len(ix) > 10:
        dt = np.median(np.diff(t[ix]))
        w = np.hanning(len(ix))[:, None]
        spec = np.fft.rfft((wheel[ix] - wheel[ix].mean(axis=0)) * w, axis=0)
        power = 2 * abs(spec) ** 2 / (len(ix) * np.sum(w * w))
        f = np.fft.rfftfreq(len(ix), dt)
        bands = [
            np.sqrt(power[(f >= lo) & (f < hi)].sum(axis=0).mean())
            for lo, hi in [(0, 2), (2, 10), (10, 25)]
        ]
    return {
        "lag_ms": lag * 1000,
        "stop_mm": stop,
        "tracking_rmse_rpm": rms(tracking),
        "cruise_band_rms_rpm": bands,
        "fft_n": len(ix),
    }, (t, wheel, a["odom_t"][o], vx * 1000)


def home(a, key="odom_pose"):
    t = a["odom_t"]
    end = a["cmd_t"][a["phase"] == "back"][-1]
    return np.nanmedian(position(a, key)[(t > end + 1) & (t < end + 3)])


# Frozen before scoring, see twin-lab-5.md. Each vector counts as one term.
PHASE_LIMITS = {
    "wheel_flow_rpm": 2.5,
    "vx_flow_mm_s": 7.0,
    "jitter_rpm": 0.5,
    "band0_2_rpm": 0.5,
    "band2_10_rpm": 0.5,
    "band10_25_rpm": 0.5,
    "start5_ms": 100.0,
    "start51_ms": 100.0,
    "stop_mm": 2.0,
    "hold_mm": 0.1,
    "breakaway_raw": 150.0,
    "burst_raw": 350.0,
    "cruise_raw": 100.0,
}
PAIR_LIMITS = {"mean_raw": 100.0, "half_difference_raw": 100.0}


def drive_currents(a, name, start, end, hit):
    """Sum signed per-wheel means. Never substitute commands for feedback."""
    j = int(name == "back")
    signs = np.array([1, -1, -1]) * (1 - 2 * j)

    def mean(t, pair, lo, hi, minimum):
        x = pair[(t >= lo) & (t < hi)]
        d = (x[:, 0].astype(float) - x[:, 1]) / 2
        return np.nanmean(d) if np.isfinite(d).sum() >= minimum else np.nan

    cruise = []
    for k in range(3):
        if "motor_feedback_raw" in a:
            m = a["motor_unit"] == k + 1
            t, pair = a["motor_t"][m], a["motor_feedback_raw"][m]
        elif "current" in a:
            t, pair = a["drive_t"], a["current"][:, k]
        else:
            cruise.append(np.nan)
            continue
        cruise.append(
            mean(t, pair, start + 1, end - 1, max(1, int((end - start - 2) * 35)))
        )

    if "burst_current" not in a:
        return np.nan, np.full(14, np.nan), signs @ cruise
    pairs = np.where(a["burst_valid"][j], a["burst_current"][j], np.nan)

    def burst(lo, width):
        return signs @ [
            mean(t - start, p, lo, lo + width, int(width * 800))
            for t, p in zip(a["burst_t"][j], pairs)
        ]

    return (
        burst(hit - start - 0.02, 0.02),
        np.array([burst(i * 0.05, 0.05) for i in range(14)]),
        signs @ cruise,
    )


def features(a, name):
    base, (t, w, o, v) = leg(a, name)
    ids = np.flatnonzero(a["phase"] == name)
    b, e = a["cmd_t"][[ids[0], ids[-1] + 1]]
    direction = 1 if name == "out" else -1
    moving = ids[direction * a["cmd_twist"][ids, 0] > 0]
    onset = a["cmd_t"][moving[0]] if moving.size else np.nan

    def first(level):
        hits = o[(o >= onset) & (direction * v >= level)]
        return hits[0] if hits.size else np.nan

    def flow(times, x):
        edges = np.searchsorted(times, b + 0.25 * np.arange(int((e - b) / 0.25) + 1))
        minimum = 0.7 * 0.25 / np.median(np.diff(times)) if len(times) > 1 else np.inf
        return np.array(
            [
                x[l:h].mean(axis=0)
                if h - l >= minimum
                else np.full(x.shape[1:], np.nan)
                for l, h in itertools.pairwise(edges)
            ]
        )

    cruise = w[(t >= b + 1) & (t < e - 1)]
    bands = base["cruise_band_rms_rpm"] if base["fft_n"] >= 100 else [np.nan] * 3
    ot = a["odom_t"]
    rest = position(a)[(ot >= e + 1) & (ot < e + 3)]
    hit = first(5)
    before, burst, current = drive_currents(a, name, b, e, hit)
    return {
        "wheel_flow_rpm": flow(t, w),
        "vx_flow_mm_s": flow(o, v),
        "jitter_rpm": rms(cruise - cruise.mean(axis=0)) if len(cruise) else np.nan,
        "band0_2_rpm": bands[0],
        "band2_10_rpm": bands[1],
        "band10_25_rpm": bands[2],
        "start5_ms": (hit - onset) * 1000,
        "start51_ms": (first(51) - onset) * 1000,
        "stop_mm": base["stop_mm"],
        "hold_mm": np.ptp(rest)
        if len(rest) >= 0.8 * 2 / np.median(np.diff(ot))
        else np.nan,
        "breakaway_raw": before,
        "burst_raw": burst,
        "cruise_raw": current,
    }


def distance(x, y):
    x, y = np.asarray(x), np.asarray(y)
    if x.shape != y.shape or not x.size or not np.isfinite([x, y]).all():
        return np.nan
    return np.sqrt(np.mean((x - y) ** 2))


def distribution_loss(real, lanes, keys=None):
    """Empirical energy score per feature in tolerance units, including diagonal."""
    if not lanes:
        raise ValueError("empty ensemble")
    terms = {}
    for k in PHASE_LIMITS if keys is None else keys:
        x = [a[k] for a in lanes]
        data = np.mean([distance(v, real[k]) for v in x])
        spread = (
            sum(distance(v, u) for i, v in enumerate(x) for u in x[:i]) / len(x) ** 2
        )
        terms[k] = (data - spread) / PHASE_LIMITS[k]
    return terms


def phase_score(real, sim):
    ratios = []

    def check(r, s, limits):
        errors = {k: distance(r[k], s[k]) for k in limits}
        ratios.extend(errors[k] / limits[k] for k in limits)
        return {"real": r, "sim": s, "errors": errors}

    result = {"limits": PHASE_LIMITS | PAIR_LIMITS}
    for name in ("out", "back"):
        result[name] = check(features(real, name), features(sim, name), PHASE_LIMITS)

    def pair(key):
        x, y = (result[n][key]["cruise_raw"] for n in ("out", "back"))
        return {"mean_raw": (x + y) / 2, "half_difference_raw": (x - y) / 2}

    result["pair"] = check(pair("real"), pair("sim"), PAIR_LIMITS)
    for name in ("out", "back"):
        for key in ("real", "sim"):
            row = result[name][key]
            row["estimated_force_N"] = row["breakaway_raw"] * 0.006197
    result["decision"] = (
        "棄却"
        if any(v > 1 for v in ratios)
        else "合格"
        if np.isfinite(ratios).all()
        else "判定不能"
    )
    return result


def compare(real, sim, repeat=None):
    result = {
        "limits": {**LIMITS, "home_error_mm": HOME_LIMIT},
        "bands_hz": [0, 2, 10, 25],
    }
    scores = []
    waves = {}
    checks = []
    for name in ("out", "back"):
        r, (t, w, o, v) = leg(real, name)
        s, (ts, ws, os, vs) = leg(sim, name)
        pred = np.column_stack([sample(ts, x, t) for x in ws.T])
        pv = sample(os, vs, o)
        dw, dv = pred - w, pv - v
        errors = {
            "wheel_rmse_rpm": rms(dw),
            "vx_rmse_mm_s": rms(dv),
            "lag_error_ms": abs(r["lag_ms"] - s["lag_ms"]),
            "stop_error_mm": abs(r["stop_mm"] - s["stop_mm"]),
        }
        if not np.isfinite(dw).any(axis=0).all():
            errors["wheel_rmse_rpm"] = np.nan
        checks.extend(value / LIMITS[k] for k, value in errors.items())
        result[name] = dict(
            real=r,
            sim=s,
            **errors,
            wheel_peak_rpm=np.nanmax(abs(dw), initial=-np.inf),
            vx_peak_mm_s=np.nanmax(abs(dv), initial=-np.inf),
            wheel_n=int(np.isfinite(dw).all(axis=1).sum()),
            odom_n=int(np.isfinite(dv).sum()),
        )
        scores.append([-r["tracking_rmse_rpm"], -s["tracking_rmse_rpm"]])
        waves[name + " vx (mm/s)"] = o, v, pv
        for i in range(3):
            waves[f"{name} ID{i + 1} (rpm)"] = t, w[:, i], pred[:, i]
    result["direction_rank_out_back"] = ranking(*np.array(scores).T, repeat)
    result["home_mm"] = {"real": home(real), "sim": home(sim)}
    if "floor_pose" in sim:
        result["home_mm"]["sim_floor"] = home(sim, "floor_pose")
    result["home_error_mm"] = abs(home(real) - home(sim))
    checks.append(result["home_error_mm"] / HOME_LIMIT)
    result["decision"] = (
        "棄却"
        if any(x > 1 for x in checks)
        else "合格"
        if np.isfinite(checks).all()
        else "判定不能"
    )
    result["phase_score"] = phase_score(real, sim)
    return result, waves


def report(waves, summary):
    body = [
        '<!doctype html><meta charset="utf-8"><title>V3 replay</title>',
        "<style>body{max-width:960px;margin:auto;font:16px sans-serif}svg{width:100%}</style>",
        '<h1>V3 指令再生</h1><p style="color:#1864ab">実機　<span style="color:#d9480f">シム</span>　横軸は秒</p>',
    ]
    for label, (t, x, y) in waves.items():
        if len(t) < 2 or not np.isfinite([x, y]).any():
            continue
        lo, hi = np.nanmin([x, y]), np.nanmax([x, y])
        body.append(
            f'<h3>{label}　{lo:.1f} ～ {hi:.1f}　({t[0]:.2f}–{t[-1]:.2f} s)</h3><svg viewBox="0 0 900 120">'
        )
        for z, color in [(x, "#1864ab"), (y, "#d9480f")]:
            path = []
            for i, v in enumerate(z):
                if np.isfinite(v):
                    op = (
                        "M"
                        if i == 0 or not np.isfinite(z[i - 1]) or t[i] - t[i - 1] > 0.04
                        else "L"
                    )
                    path.append(
                        f"{op}{899 * (t[i] - t[0]) / np.ptp(t):.2f},{118 - 116 * (v - lo) / max(hi - lo, 1e-8):.2f}"
                    )
            body.append(f'<path fill="none" stroke="{color}" d="{" ".join(path)}"/>')
        body.append("</svg>")
    return "".join(body) + "<pre>" + summary + "</pre>"


def clean(x):
    if isinstance(x, np.ndarray):
        return clean(x.tolist())
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return list(map(clean, x))
    return None if isinstance(x, float) and not np.isfinite(x) else x


def rank_directory(real, directory):
    """Rank individual lanes on outbound only, then report held-out ranks."""
    rows = []
    for path in sorted(directory.glob("*/run.npz")):
        with np.load(path) as data:
            summary, _ = compare(real, dict(data))
        row = {
            "lane": path.parent.name,
            "legacy": summary["decision"],
            "phase": summary["phase_score"]["decision"],
        }
        for name in ("out", "back"):
            item = summary["phase_score"][name]
            row[name] = sum(distribution_loss(item["real"], [item["sim"]]).values())
            row[name + "_wheel_rmse_rpm"] = summary[name]["wheel_rmse_rpm"]
        rows.append(row)
    if not rows:
        raise ValueError("no lanes")

    def ranks(name, subset):
        vals = np.array([r[name] for r in subset])
        return np.array(
            [
                1 + np.sum(vals < x) + (np.sum(vals == x) - 1) / 2
                if np.isfinite(x)
                else np.nan
                for x in vals
            ]
        )

    for name in ("out", "back"):
        for row, rank in zip(rows, ranks(name, rows)):
            row[name + "_rank"] = rank
    valid = [r for r in rows if np.isfinite([r["out"], r["back"]]).all()]
    x, y = (ranks(name, valid) for name in ("out", "back"))
    rows.sort(key=lambda r: r["out"] if np.isfinite(r["out"]) else np.inf)
    return {
        "n_complete": len(valid),
        "srcc": np.corrcoef(x, y)[0, 1]
        if len(x) > 1 and np.ptp(x) and np.ptp(y)
        else None,
        "rows": rows,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("real", type=Path)
    ap.add_argument("sim", type=Path)
    ap.add_argument("-o", required=True, type=Path)
    ap.add_argument("--html", type=Path)
    ap.add_argument(
        "--repeat-rpm",
        type=float,
        help="same-condition real tracking RMSE repeat spread",
    )
    ap.add_argument(
        "--pair",
        nargs=2,
        type=Path,
        action="append",
        help="additional real/sim condition for between-run ranking",
    )
    ap.add_argument(
        "--rank", action="store_true", help="sim is a directory containing lane/run.npz"
    )
    args = ap.parse_args()
    if args.rank:
        with np.load(args.real) as r:
            table = rank_directory(dict(r), args.sim)
        args.o.write_text(
            json.dumps(clean(table), ensure_ascii=False, indent=2, allow_nan=False)
            + "\n"
        )
        return
    with np.load(args.real) as r, np.load(args.sim) as s:
        result, waves = compare(dict(r), dict(s), args.repeat_rpm)
    if args.pair:
        rows = []
        for real, sim in [(args.real, args.sim), *args.pair]:
            row = []
            for path in (real, sim):
                with np.load(path) as data:
                    run = dict(data)
                row.append(
                    -rms(
                        np.array(
                            [
                                leg(run, k)[0]["tracking_rmse_rpm"]
                                for k in ("out", "back")
                            ]
                        )
                    )
                )
            rows.append(row)
        result["run_scores_rpm"] = rows
        result["run_rank"] = ranking(*np.array(rows).T, args.repeat_rpm)
    summary = json.dumps(clean(result), indent=2, ensure_ascii=False, allow_nan=False)
    args.o.write_text(summary + "\n")
    if args.html:
        args.html.write_text(report(waves, summary))


if __name__ == "__main__":
    main()
