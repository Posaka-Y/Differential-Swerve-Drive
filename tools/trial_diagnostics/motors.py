"""Read-only DEV6 motor diagnostics. All cutoffs here are for offline triage.

Drive time is local to the given CSV. No attempt is made to infer the order of
command and feedback within a tick, or to change a stop decision.
"""

import csv
import itertools
import re
from pathlib import Path

CPR = 8192
CLOCK = 1 << 32


def _delta(a, b):
    return (b - a + CPR // 2) % CPR - CPR // 2


def _row(row, j):
    rpm, angle, command, reply = (
        int(row[field + j]) for field in ("rpm", "angle", "cmd", "feedback")
    )
    if row["fresh" + j] not in ("0", "1") or row["cmd_enqueued"] not in ("0", "1"):
        raise ValueError("invalid valid bit")
    if not 0 <= angle < CPR or not all(
        -32768 <= v < 32768 for v in (rpm, command, reply)
    ):
        raise ValueError("invalid motor telemetry")
    return {
        "drive_ms": int(row["drive_ms"]),
        "rpm": rpm,
        "angle": angle,
        "cmd": command,
        "feedback": reply,
        "fresh": row["fresh" + j] == "1",
        "enqueued": row["cmd_enqueued"] == "1",
    }


def _spikes(fresh):
    hits = []
    for t in sorted(fresh, key=lambda t: (abs(t), t)):
        if not (t - 1 in fresh and t + 1 in fresh):
            continue
        rows = [fresh[x] for x in (t - 1, t, t + 1)]
        a, b, c = [r["rpm"] for r in rows]
        if abs(b) <= 200 or max(abs(a), abs(c)) >= 20:
            continue
        angles = [r["angle"] for r in rows]
        delta = _delta(angles[0], angles[2])
        hits.append(
            {
                "drive_ms": rows[1]["drive_ms"],
                "offset_ms": t,
                "rpm": [a, b, c],
                "angle_counts": angles,
                "angle_delta_counts": delta,
                "mixed_bytes_match": (a & 0xFF00 | c & 0xFF) == (b & 0xFFFF),
                "cmd_raw": [r["cmd"] for r in rows],
                "feedback_raw": [r["feedback"] for r in rows],
            }
        )
    return hits


def _motion(rows, fresh):
    samples = [(t, r) for t, r in fresh.items() if abs(t) <= 150]
    if not samples:
        return None
    # Sum only consecutive fresh intervals. Do not bridge a held sample or a gap.
    angle = integral = intervals = 0
    for (t, a), (u, b) in itertools.pairwise(samples):
        if u != t + 1:
            continue
        angle += _delta(a["angle"], b["angle"])
        integral += (a["rpm"] + b["rpm"]) * 0.003
        intervals += 1
    lo, hi = samples[0][0], samples[-1][0]
    return {
        "start_ms": samples[0][1]["drive_ms"],
        "end_ms": samples[-1][1]["drive_ms"],
        "intervals_ms": intervals,
        "span_ms": hi - lo,
        "missing_ticks": hi - lo + 1 - sum(lo <= t <= hi for t in rows),
        "angle_delta_deg": round(angle * 360 / CPR, 4),
        "rpm_integral_deg": round(integral, 4),
        "peak_abs_rpm": max(abs(r["rpm"]) for _, r in samples),
    }


def _motor(rows):
    fresh = {t: r for t, r in rows.items() if r["fresh"]}
    motion = _motion(rows, fresh)
    spikes = _spikes(fresh)
    near = spikes[0] if spikes and abs(spikes[0]["offset_ms"]) <= 25 else None
    obs = {
        "fresh_count": len(fresh),
        "held_count": len(rows) - len(fresh),
        "not_enqueued": sum(not r["enqueued"] for r in rows.values()),
        "center": rows.get(0),
        "peak_abs_rpm": motion["peak_abs_rpm"] if motion else None,
        "spike": near,
        "window_spike_count": len(spikes),
        "motion": motion,
        "peak_abs_cmd_raw": max((abs(r["cmd"]) for r in rows.values()), default=None),
        "peak_abs_feedback_raw": max(
            (abs(r["feedback"]) for r in fresh.values()), default=None
        ),
    }
    if 0 not in fresh or not motion:
        kind, reason = "insufficient_data", "中心時刻の新着返信なし"
    elif near and abs(near["angle_delta_counts"]) <= 5:
        kind, reason = (
            "isolated_rpm_spike",
            "3連続新着の中央1点だけが大きく、前後の角度差は5カウント以内",
        )
    elif (
        motion["missing_ticks"]
        or motion["intervals_ms"] < 20
        or motion["intervals_ms"] < 0.95 * motion["span_ms"]
    ):
        kind, reason = "insufficient_data", "角度と速度を比較できる連続新着区間が不足"
    else:
        deg = motion["angle_delta_deg"]
        rpm_deg = motion["rpm_integral_deg"]
        if (
            abs(deg) >= 3
            and deg * rpm_deg > 0
            and abs(deg - rpm_deg) <= max(1, 0.2 * abs(deg))
        ):
            kind, reason = (
                "rotation_supported",
                "周辺区間のローター角変化と速度積分の方向・大きさが整合",
            )
        elif motion["peak_abs_rpm"] < 20 and abs(deg) < 1:
            kind, reason = "quiet", "周辺区間で大きなローター回転の証拠なし"
        else:
            kind, reason = "inconclusive", "単発変化か継続回転かを識別する証拠が不足"
    return {"observed": obs, "inference": {"kind": kind, "reason": reason}}


def analyze_motor(path, center_ms, radius_ms=2000):
    """Describe both rotors around a local drive timestamp in motor_N.csv."""
    path = Path(path)
    match = re.fullmatch(r"motor_([123])\.csv", path.name)
    if not match or not 0 <= center_ms < CLOCK or not 0 <= radius_ms < CLOCK // 2:
        raise ValueError(
            "expected motor_1..3.csv, uint32 center and nonnegative radius"
        )
    series = {"M1": {}, "M2": {}}
    with path.open(newline="", encoding="utf-8-sig") as stream:
        for r in csv.DictReader(stream):
            ms = int(r["drive_ms"])
            if not 0 <= ms < CLOCK:
                raise ValueError("invalid drive timestamp")
            t = (ms - center_ms + CLOCK // 2) % CLOCK - CLOCK // 2
            if abs(t) > radius_ms:
                continue
            if t in series["M1"]:
                raise ValueError("duplicate drive timestamp")
            for name, rows in series.items():
                rows[t] = _row(r, name[1])
    times = list(series["M1"])
    if times != sorted(times):
        raise ValueError("drive timestamps out of order")
    return {
        "unit": int(match[1]),
        "center_ms": center_ms,
        "window": {
            "radius_ms": radius_ms,
            "records": len(times),
            "first_offset_ms": times[0] if times else None,
            "last_offset_ms": times[-1] if times else None,
            "missing_ticks": times[-1] - times[0] + 1 - len(times) if times else 0,
        },
        "motors": {key: _motor(rows) for key, rows in series.items()},
    }
