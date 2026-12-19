"""Same-clock comparison of V3 longitudinal cross cycles."""

import argparse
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
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, list):
        return list(map(clean, x))
    return None if isinstance(x, float) and not np.isfinite(x) else x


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
    args = ap.parse_args()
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
