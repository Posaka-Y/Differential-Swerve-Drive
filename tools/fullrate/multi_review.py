"""復号後の複数試験をまとめ、標準出力にJSON、標準エラーに現地用要約。"""

import json
import sys
from itertools import groupby
from pathlib import Path

import numpy as np
from mcap.reader import make_reader
from scipy.stats import binomtest, chi2

from tools.fullrate.multi_plan import PRESETS, Hold
from tools.fullrate.repeat_review import half_delay
from tools.fullrate.speed_spectrum import peaks, series
from tools.fullrate.steady_ab import commands, plateaus
from tools.fullrate.stop_hold import diagnostics, event_details, holds


def unwrap(a, limit):
    # 連続した5 msブロックの先頭だけに適用番号がある。
    idx = a[:, 2] == 0
    seq = a[idx, 1]
    delta = np.diff(seq) % 65536
    if not len(seq) or not 1 <= seq[0] <= 20 or np.any(delta > 50):
        raise ValueError("適用連番が不連続")
    a[idx, 1] = seq[0] + np.cumsum(np.r_[0, delta])
    if a[idx, 1][-1] > limit:
        raise ValueError("中央連番超過")


def spikes(b):
    for j in range(2):
        v = abs(b[:, 11 + j])
        k = (
            np.flatnonzero(
                (v[1:-1] > 200)
                & (v[:-2] < 20)
                & (v[2:] < 20)
                & np.lib.stride_tricks.sliding_window_view(b[:, 5 + j], 3).all(1)
            )
            + 1
        )
        for n in k:
            d = int((b[n + 1, 13 + j] - b[n - 1, 13 + j] + 4096) % 8192 - 4096)
            if abs(d) <= 5:
                yield {"ms": int(b[n, 0]), "motor": j + 1, "delta_counts": d}


def replay(rows, rest):
    phase = rows[0]["phase"]
    h = Hold(rows[0]["t"])
    since = None
    for r in rows:
        if not r.get("odometry") or not r.get("drive"):
            break
        p, w = r["odometry"], r["drive"][4:7]
        still = np.hypot(*p[4:6]) < 0.01 and abs(p[6]) < 0.02 and max(map(abs, w)) < 3
        try:
            h.observe(r["t"], p, w, still, rest, phase)
        except RuntimeError as exc:
            return {"decision": str(exc), "events": h.events}
        if not still:
            since = None
        elif since is None:
            since = r["t"]
    return {
        "decision": "静止成立"
        if since and rows[-1]["t"] - since >= rest
        else "待機・観測終了",
        "events": h.events,
    }


def host(folder, meta):
    with next((folder / "bag").glob("*.mcap")).open("rb") as f:
        rows = [
            json.loads(m.data[8:].rstrip(b"\0"))
            for _, _, m in make_reader(f).iter_messages(topics=["/trial/sample"])
        ]
    legs = []
    replayed = []
    yaw = identity = None
    for phase, g in groupby(range(len(rows)), key=lambda j: rows[j]["phase"]):
        indices = list(g)
        part = rows[indices[0] : indices[-1] + 1]
        r = part[0]
        if phase not in ("start", "turn", "home", "out", "back"):
            continue
        if identity is None:
            identity = (r["boot"], r["epoch"])
        if any(
            x["run_id"] != folder.name or (x["boot"], x["epoch"]) != identity
            for x in part
        ):
            raise ValueError("試験ID・起動番号・世代不一致")
        if yaw is None:
            yaw = r["odometry"][3]
        rpm = r.get("trial_rpm_limit", meta.get("trial_rpm_limit", 30))
        index = r.get("round_index", 1)
        name = r.get("condition", f"旧{rpm}")
        if phase in ("start", "turn", "home"):
            replayed.append(
                dict(
                    phase=phase,
                    index=index,
                    **replay(
                        rows[indices[0] : indices[-1] + 2], 5 if name == "hold" else 3
                    ),
                )
            )
            continue
        rounds = meta.get("rounds", [])
        record = rounds[index - 1] if index <= len(rounds) else meta
        stop = record.get("leg_stops", {}).get(phase)
        legs.append(
            {
                "condition": name,
                "index": index,
                "round": r.get("condition_round", index),
                "phase": phase,
                "rpm": rpm,
                "half_delay_ms": half_delay(part, phase, yaw, rpm),
                "stop": stop,
                "home_m_deg": record.get("home_m_deg"),
                "peaks_hz": {},
            }
        )
    return legs, replayed


def trial(folder):
    meta = json.loads((folder / "result.json").read_text())
    info = json.loads((folder / "fullrate.json").read_text())
    if (
        "trial_rpm_limit" not in meta
        and info["units"]
        and any(u["records"] for u in info["units"])
    ):
        refs = commands(folder, None, wide=True)
        meta["trial_rpm_limit"] = round(max(abs(v[0][3]) for v in refs.values()) / 1000)
    else:
        refs = None
    legs, history = host(folder, meta)
    rounds = meta.get("rounds", [{}] if meta["completed"] else [])
    done = []
    count = 0
    for c in PRESETS.get(meta.get("preset"), []):
        count += c.count
        if count <= len(rounds):
            done.append(c.name)
    result = {
        "trial": folder.name,
        "completed": meta["completed"],
        "off": meta["off"],
        "completed_rounds": len(rounds),
        "completed_conditions": done,
        "condition": meta.get("condition", legs[-1]["condition"] if legs else "始点"),
        "round": meta.get("condition_round", meta.get("round_index", 1)),
        "end": meta.get("first_stop"),
        "error": meta.get("error"),
        "host_events": meta.get("events"),
        "replay": history,
        "legs": legs,
        "holds": [],
    }
    if not legs:
        return result
    if (
        info["decoder_errors"]
        or len(info["units"]) != 3
        or any(not u["continuous"] or u["not_enqueued"] for u in info["units"])
    ):
        raise ValueError("1 kHz収録不連続")
    refs = refs or commands(folder, None, wide=True)
    for i, tr in enumerate(diagnostics(folder)):
        a = np.loadtxt(
            folder / f"motor_{i + 1}.csv", delimiter=",", skiprows=1, dtype=np.int64
        )
        if (
            len(a) != info["units"][i]["records"]
            or not np.all(np.diff(a[:, 0]) == 1)
            or not np.array_equal(a[tr[:, 0] - a[0, 0], 7:9], tr[:, 1:3])
        ):
            raise ValueError("駆動時刻・診断不一致")
        unwrap(a, len(refs))
        prev = a[0, 0]
        for n, b in holds(a, refs, i, include_short_tail=True):
            if len(b) < 800 and (n > len(legs) or not legs[n - 1]["stop"]):
                continue
            leg = legs[n - 1]
            t = int(b[0, 0])
            raw = a[prev - a[0, 0] : t - a[0, 0]]
            prev = b[-1, 0]
            heads = raw[raw[:, 2] == 0]
            speeds = np.array([refs[k][i][3] for k in heads[:, 1]])
            rpm = round(max(abs(speeds)) / 1000)
            if rpm > leg["rpm"] or not rpm:
                raise ValueError("脚と駆動記録が不一致")
            sign = int(np.sign(speeds[np.argmax(abs(speeds))]))
            try:
                x = next(plateaus(raw, refs, i, leg["rpm"], 1002, signs=[sign]))
                leg["peaks_hz"][i + 1] = peaks(series(raw, x))["peaks_hz_above_5"]
            except ValueError as exc:
                leg["peaks_hz"][i + 1] = str(exc)
            events = event_details(b, tr)
            for e in events:
                e["motors"] = [
                    j + 1
                    for j, d in enumerate(e["angle_change_deg"])
                    if abs(d) > 5 * 360 / 8192
                ]
            prior = tr[(tr[:, 0] < t) & (tr[:, 0] >= t - 200)]
            completed = leg["index"] <= len(rounds) or (
                leg["phase"] == "out" and n < len(legs)
            )
            result["holds"].append(
                {
                    "unit": i + 1,
                    "hold": n,
                    "condition": leg["condition"],
                    "round": leg["round"],
                    "leg": leg["phase"],
                    "start_ms": t,
                    "duration_ms": len(b),
                    "censored": not completed,
                    "timeout": (leg["stop"] or {}).get("timeout"),
                    "pre_si_di_m1_m2": prior[:, [4, 7, 1, 2]].mean(0).tolist()
                    if len(prior)
                    else None,
                    "events": events,
                    "spikes": list(spikes(b)),
                }
            )
    return result


def stats(items):
    # 3局同時観測時は一つの停止として数える。観測時間は短い局に合わせる。
    groups = {}
    for trial, h in items:
        groups.setdefault((trial, h["hold"]), []).append(h)
    seconds = sum(min(x["duration_ms"] for x in g) for g in groups.values()) / 1000
    k = sum(any(x["events"] for x in g) for g in groups.values())
    events = sum(len(h["events"]) for _, h in items)
    n = len(groups)
    if not n:
        return {"stops": 0}
    return {
        "stops": n,
        "affected": k,
        "events": events,
        "seconds": seconds,
        "censored": sum(any(x["censored"] for x in g) for g in groups.values()),
        "fraction95": list(binomtest(k, n).proportion_ci()),
        "per_s": events / seconds,
        "rate95": [
            chi2.ppf(0.025, 2 * events) / 2 / seconds if events else 0.0,
            chi2.ppf(0.975, 2 * events + 2) / 2 / seconds,
        ],
    }


def report(paths):
    runs = [trial(p) for p in paths]
    if len({r["trial"] for r in runs}) != len(runs):
        raise ValueError("試験ID重複")
    items = [(r["trial"], h) for r in runs for h in r["holds"]]
    out = {
        "runs": runs,
        "total": stats(items),
        "note": "同一励磁内の保持は独立でない。95%区間は参考値。",
    }
    for key in ("unit", "condition"):
        out[key] = {
            v: stats([x for x in items if x[1][key] == v])
            for v in sorted({h[key] for _, h in items})
        }
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("試験フォルダを指定")
    out = report(list(map(Path, sys.argv[1:])))
    for r in out["runs"]:
        h = r["host_events"]
        print(
            r["trial"],
            "完走" if r["completed"] else "中止",
            r["completed_rounds"],
            "往復成立",
            ",".join(r["completed_conditions"]),
            r["condition"],
            r["round"],
            (r["end"] or {}).get("phase"),
            r["error"] or "",
            "OFF",
            r["off"],
            "再回転 ホスト",
            len(h) if h is not None else "旧版未記録",
            "1 kHz",
            sum(len(x["events"]) for x in r["holds"]),
            file=sys.stderr,
        )
    t = out["total"]
    print(
        f"全体 {t.get('affected', 0)}/{t['stops']}停止、観測{t.get('seconds', 0):.2f}秒",
        out["note"],
        file=sys.stderr,
    )
    print(json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False))
