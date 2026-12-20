"""停止保持の事後解析。引数はローカル試験ルート。"""

import json
import sys
from itertools import groupby
from pathlib import Path

import numpy as np
from mcap.reader import make_reader

from tools.fullrate.hold_inputs import RUNS, _traces, commands
from tools.fullrate.multi_review import spikes, unwrap
from tools.fullrate.stop_hold import holds, late_runs

OUT = Path(__file__).parent


def remove(row):
    _, a, b, p, i, sa, _dp, d, _da = row[:9]
    ff = (a + b) / 2 - p - i - sa
    return {"sP": p, "sI": i, "sFF": ff, "dI": d}, {
        name: [a - v, b - w]
        for name, v, w in [
            ("sP", p, p),
            ("sI", i, i),
            ("sFF", ff, ff),
            ("dI", d, -d),
            ("band", p + ff, p + ff),
        ]
    }


def movement(z, k, end):
    # 閾値に達した側の回転を遡る。角度の微動とRPM判定は別。
    j = np.argmax(abs(z[end] - z[k - 30]))
    base = np.median(z[k - 200 : k - 150, j])
    onset = k - 150 + np.flatnonzero(abs(z[k - 150 : end + 1, j] - base) > 5)[0]
    if len(z) - end < 100:
        return j, onset, None
    w = np.lib.stride_tricks.sliding_window_view(z[end:], 100, axis=0)
    still = np.flatnonzero((np.ptp(w, axis=2) <= 5).all(1))
    return j, onset, end + still[0] if len(still) else None


def at(x, t):
    if x[0, 0] > t:
        raise ValueError("先行標本なし")
    return x[np.searchsorted(x[:, 0], t, "right") - 1]


def chart(title, x, y, b, z, k, q, rest, start):
    lo = max(0, start - 50)
    hi = min(len(b) - 1, k + 550)

    def X(t):
        return 120 + 850 * (t - lo) / (hi - lo)

    svg = [f'<section><h2>{title}　判定 {k} ms</h2><svg viewBox="0 0 1000 430">']
    t = np.arange(lo, hi + 1)

    def line(u, v, h, scale, color, label, step=1):
        sel = np.flatnonzero((u >= lo) & (u <= hi))[::step]
        points = " ".join(f"{X(u[i]):.1f},{h - v[i] * scale:.1f}" for i in sel)
        if label:
            svg.append(
                f'<text x="0" y="{h}">{label}</text><path d="M120 {h}H970" stroke="#ccc"/>'
            )
        svg.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="1.6" points="{points}"/>'
        )

    for j, c in enumerate(["#076798", "#d85a22"]):
        line(
            t,
            b[t, 7 + j],
            75,
            0.044,
            c,
            "±1500 raw" if not j else "",
            max(1, len(t) // 900),
        )
        line(
            t,
            (z[t, j] - z[q, j]) * 360 / 8192,
            310,
            0.85,
            c,
            "±100°" if not j else "",
            max(1, len(t) // 900),
        )
    line(x[:, 0], x[:, 1], 181, 62, "#764297", "±0.65°")
    line(y[:, 0], y[:, 4], 75, 0.044, "#188254", "")
    for l, c in [(q, "#555"), (k, "#b11"), (rest, "#188254")]:
        if l is not None and l <= hi:
            svg.append(f'<path d="M{X(l)} 5V395" stroke="{c}" stroke-dasharray="4 4"/>')
    for l in np.linspace(lo, hi, 6):
        svg.append(f'<text x="{X(l)}" y="416" text-anchor="middle">{l:.0f}</text>')
    return "".join(svg) + "</svg></section>"


def review(b, diag, state, target, tag, plots):
    t = b[0, 0]
    x = np.array([(m - t, v / 1000 - target) for m, v in state if t <= m < t + len(b)])
    y = np.array(
        [
            [p[0] - t, *p[4:6], *p[-6:], *p[12:14]]
            for p in diag
            if t <= p[0] < t + len(b)
        ]
    )
    assert np.array_equal(b[y[:, 0], 7:9], y[:, 1:3])
    z = np.unwrap(b[:, 13:15], period=8192, axis=0)

    def snap(m):
        r = at(y, m)
        return {
            "ms": r[0],
            "cmd": r[1:3],
            "rotor_deg": b[r[0], 13:15] * 360 / 8192,
            "err_deg": at(x, r[0])[1],
            "terms": remove(r)[0],
            "temp_C": r[9:],
        }

    events = []
    start = 600
    for h in late_runs(b):
        k = h[0]
        j, q, rest = movement(z, k, h[-1])
        r = at(y, q - 1)
        _, without = remove(r)
        pre = b[q - 20 : q]
        before = b[r[0] - 19 : r[0] + 1]
        post = min(len(b) - 1, k + 400)
        a = x[(x[:, 0] >= q) & (x[:, 0] <= post), 1]
        events.append(
            {
                "k": k,
                "streak": len(h),
                "rpm": max(abs(b[h, 11] - b[h, 12])) * 32 / 418,
                "motor": j + 1,
                "onset": q,
                "rest": rest,
                "early": snap(start),
                "pre": snap(q - 1),
                "without": without,
                "reply_at_diag": [
                    np.median(before[before[:, 5 + l] == 1, 9 + l]) for l in range(2)
                ],
                "cmd20": np.median(pre[:, 7:9], 0),
                "reply20": [
                    np.median(pre[pre[:, 5 + l] == 1, 9 + l]) for l in range(2)
                ],
                "delta_deg": (z[h[-1]] - z[k - 30]) * 360 / 8192,
                "angle_range": [min(a), max(a)],
                "after_ms": post,
                "after_err": at(x, post)[1],
                "rest_err": at(x, rest)[1] if rest is not None else None,
            }
        )
        plots.append(chart(tag, x, y, b, z, k, q, rest, start))
        start = post
    w = np.lib.stride_tricks.sliding_window_view(b[600:, 7:9], 170, axis=0).mean(2)
    late = x[x[:, 0] >= 600, 1]
    return {
        "start_ms": t,
        "duration": len(b),
        "target": target,
        "arrival": x[0],
        "rotor_0_300_deg": (z[300] - z[0]) * 360 / 8192,
        "settle": snap(600),
        "temp_range": [y[:, 9:].min(0), y[:, 9:].max(0)],
        "arrival_err_ms_deg": x[x[:, 0] <= 400][::2],
        "late_rotor_span_deg": np.ptp(z[600:], axis=0) * 360 / 8192,
        "last": snap(len(b) - 1),
        "late_range": [min(late), max(late)],
        "peak170": abs(w).max(0),
        "spikes": list(spikes(b)),
        "events": events,
    }


def host(f):
    meta = json.loads((f / "result.json").read_text())
    with next((f / "bag").glob("*.mcap")).open("rb") as src:
        rows = [
            json.loads(m.data[8:].rstrip(b"\0"))
            for _, _, m in make_reader(src).iter_messages(topics=["/trial/sample"])
        ]
    phases = []
    for phase, g in groupby(rows, key=lambda x: x["phase"]):
        if phase in ("start", "turn", "home", "out", "back"):
            p = list(g)
            phases.append(
                [
                    phase,
                    np.degrees(p[-1]["odometry"][3] - p[0]["odometry"][3]),
                    max(abs(r["vx"]) for r in p),
                ]
            )
    return {
        "error": meta["error"],
        "off": meta["off"],
        "phases": phases,
        "home_deg": [p["home_m_deg"][2] for p in meta["rounds"]],
        "sample_gap_s": max(np.diff([r["t"] for r in rows])),
        "gaps_s": {
            r["topic"]: r["detected_at"] - r["last_rx"]
            for r in meta.get("comparison_gaps", [])
        },
        "event_shift_mm": max(
            [e["shift_m"] * 1000 for e in meta["events"]], default=None
        ),
    }


def clean(x):
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, (list, np.ndarray)):
        return [clean(v) for v in x]
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, float):
        return round(x, 4)
    return x


def main(root):
    plots = []
    result = {}
    for key in [
        "084653-0abcaaa4",
        "085520-2286e2e4",
        "085207-1f3d91e6",
        *(k for k in RUNS if not k.startswith("073715")),
    ]:
        multi = key.startswith("08")
        f = root / (("multi-a-" if multi else "cross-cycle-") + "20261220-" + key)
        run = result[f.name] = {}
        if multi:
            run["host"] = host(f)
        if key.startswith("085207"):
            continue
        a = [
            np.loadtxt(f / f"motor_{i}.csv", delimiter=",", skiprows=1, dtype=np.int64)
            for i in (1, 2, 3)
        ]
        d, s = _traces(f, [int(x[0, 0]) for x in a])
        refs = commands(f, None, wide=True)
        meta = json.loads((f / "fullrate.json").read_text())
        assert not meta["decoder_errors"]
        for i, u in enumerate(a):
            assert (
                np.all(np.diff(u[:, 0]) == 1)
                and np.all(u[:, 4])
                and len(u) == meta["units"][i]["records"]
            )
            unwrap(u, max(refs))
            for n, b in holds(u, refs, i, include_short_tail=True):
                label = f"ID{i + 1}-{n}"
                run[label] = review(
                    b,
                    d[i],
                    s[i],
                    refs[b[0, 1]][i][0] / 1000,
                    key[:6] + " " + label,
                    plots,
                )
    (OUT / "results.json").write_text(
        json.dumps(clean(result), ensure_ascii=False, indent=1, allow_nan=False) + "\n"
    )
    (OUT / "waves.html").write_text(
        """<!doctype html><html lang=ja><meta charset=utf-8><title>停止保持の再回転</title>
<style>body{font:16px sans-serif;background:#eef3f6;color:#183144;margin:3%}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,600px),1fr));gap:16px}section{background:white;padding:14px;break-inside:avoid}h2{font-size:18px}svg{width:100%;font-size:17px}</style>
<h1>停止保持の再回転　2026-12-20</h1><p>試験時刻・局番号・停止順。横軸はゼロ指令からの ms。各段中央がゼロ。区間ごとに時間幅が異なる。</p>
<p>上　<b style="color:#076798">M1</b>・<b style="color:#d85a22">M2</b> 指令と <b style="color:#188254">操舵I</b>　／　中　実舵角 − 目標　／　下　離脱目安からのローター角変化（上と同色）</p>
<p>破線は灰が主側の角度変化、赤が3 rpm判定、緑が両側100 ms静穏の先頭（範囲外・未確認時は省略）。描画は間引き、診断・舵角は観測点間を直線で接続。</p><main>"""
        + "".join(plots)
        + "</main></html>"
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
