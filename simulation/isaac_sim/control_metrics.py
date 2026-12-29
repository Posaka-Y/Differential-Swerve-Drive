"""Closed-loop figure-eight scores. Never turn an incomplete second crossing into a zero error."""

import json
import math
from functools import lru_cache

import numpy as np
from curve_validation import cross_track
from path_planner import LineSegment, plan_from_dict
from scipy.signal import butter, sosfiltfilt

TARGET_MPS = 2.0
CLOSURE_MM = 30.0
CLOSURE_DEG = 2.0
WINDOW = 0.10
EXIT_M = 0.35
CRITERIA = {
    "target_mps_each": TARGET_MPS,
    "window_s": WINDOW,
    "exit_half_window_m": EXIT_M,
    "closure_mm": CLOSURE_MM,
    "closure_deg": CLOSURE_DEG,
    "terminal": "native settled with a complete 3 s rest and no rest fault",
    "speed": "peak of centered 100 ms displacement inside each straight; independently tracked for F405 and truth",
}


@lru_cache(maxsize=8)
def geometry(key):
    spec = json.loads(key)
    tr = plan_from_dict(spec)
    lines = [seg for seg in tr.path.segments if isinstance(seg, LineSegment) and seg.s1 - seg.s0 > 0.50]
    if len(lines) != 2 or tr.bounds()["max_abs_yaw_deg"] > 0.001:
        raise ValueError("expected two long straights and fixed heading")
    return tr, lines


def peak_speed(trace, phase, line, pair):
    """Both endpoints of every difference must lie inside the blended straight."""
    t = trace[:, 0]
    dist = phase
    if dist[0] > line.s0 or dist[-1] < line.s1:
        return None
    k = round(WINDOW / 0.01)
    mask = (dist[:-k] >= line.s0) & (dist[k:] <= line.s1)
    if not mask.any():
        return None
    speeds = np.linalg.norm(trace[k:, pair : pair + 2] - trace[:-k, pair : pair + 2], axis=1) / (1000 * WINDOW)
    j = int(np.argmax(np.where(mask, speeds, -1.0)))
    return {"peak_mps": float(speeds[j]), "at_s": float((t[j] + t[j + k]) / 2)}


def metrics(lane, trace, stop, invalid, spec):
    """Project at logged reference phase. Positive tangent error means ahead of schedule."""
    if trace.ndim != 2 or trace.shape[1] != 26 or len(trace) < 2 or not np.isfinite(trace).all():
        raise ValueError("invalid trace")
    t = trace[:, 0]
    if t[0] != 0 or not np.allclose(np.diff(t), 0.01, atol=1e-7):
        raise ValueError("expected continuous 10 ms trace")
    row = {
        "case": lane["case"],
        "setting": lane["setting"],
        "target_mps": spec["constraints"]["v_max_mps"],
        "reason": stop["reason"],
        "motion_s": stop["motion_s"],
        "rest_fault": stop.get("rest_fault"),
        "finished": False,
        "settled": False,
        "both_fast": False,
        "returned": False,
        "success": False,
        "valid": not invalid,
        "peak_rpm": float(abs(trace[:, 13:16]).max()),
        "command_rpm": float(abs(trace[:, 23:26]).max()),
        "crossings": [],
    }
    if row["command_rpm"] > spec["constraints"]["wheel_max_rpm"] + 0.002:
        raise ValueError("wheel command exceeded cap")
    if invalid or not stop["phase"] or stop["reason"] == "running":
        row["reason"] = "invalid" if invalid else "incomplete"
        return row
    host = np.array(stop["phase"])
    if "guard_phase" in stop and stop["motion_s"] > host[-1, 0]:
        host = np.vstack([host, [stop["motion_s"], stop["guard_phase"]]])
    if len(host) < 2:
        return row
    stamps, phases = host.T
    if (
        stamps[0] != 0
        or np.any(np.diff(stamps) <= 0)
        or np.any(np.diff(stamps) > 0.031)
        or np.any(np.diff(phases) < -1e-7)
        or stamps[-1] > t[-1] + 1e-6
    ):
        raise ValueError("invalid host clock or phase")
    tr, lines = geometry(json.dumps({k: v for k, v in spec.items() if k != "follower"}, sort_keys=True))
    if phases[-1] > tr.duration_s + 0.0001:
        raise ValueError("phase passed trajectory end")
    refs = [tr.sample(float(u)) for u in phases]
    s = np.array([a.s_m for a in refs])
    xy = 1000 * np.array([(a.x_m, a.y_m) for a in refs])
    tangent = np.array([(a.tx, a.ty) for a in refs])
    normal = tangent[:, ::-1] * [-1, 1]
    held = np.maximum(0, np.rint(1000 * stamps).astype(int) // 10 - lane.get("pose_lag_ms", 0) // 10)
    truth = np.column_stack([np.interp(stamps, t, z) for z in trace[:, 1:3].T])
    estimator = trace[held, 4:6]
    ahead = {}
    for key, positions in [("f405", estimator), ("truth", truth)]:
        delta = positions - xy
        row[key + "_peak_mm"] = float(np.linalg.norm(delta, axis=1).max())
        ahead[key] = (delta * tangent).sum(1)
        row[key + "_normal_peak_mm"] = float(abs((delta * normal).sum(1)).max())
    # The native follower rejects an out-of-bounds step before logging its last phase.
    # Retain its reported peak when reading older files.
    if stop["reason"].startswith("trajectory follower: position error "):
        report = float(stop["reason"].split("position error ")[1].split()[0])
        row["f405_peak_mm"] = max(row["f405_peak_mm"], report)
    active = t <= stamps[-1] + 1e-8
    segment = trace[active]
    along_grid = np.interp(t[active], stamps, s)
    for line in lines:
        cross = {}
        for key, pair in (("f405", 4), ("truth", 1)):
            speed = peak_speed(segment, along_grid, line, pair)
            cross[key + "_mps"] = speed["peak_mps"] if speed else None
            cross[key + "_at_s"] = speed["at_s"] if speed else None
            window = np.abs(s - line.s1) <= EXIT_M
            cross[key + "_lead_mm"] = (
                float(np.max(ahead[key][window])) if window.any() and s[-1] >= line.s1 + EXIT_M else None
            )
            before = (s >= line.s1 - EXIT_M) & (s <= line.s1)
            cross[key + "_approach_mm"] = (
                float(np.max(ahead[key][before])) if before.any() and s[-1] >= line.s1 else None
            )
        row["crossings"].append(cross)
    if len(segment) > 100:
        steer = segment[::2, 10:13]
        hp = sosfiltfilt(butter(3, 3.0, btype="highpass", fs=50, output="sos"), steer, axis=0)
        row["steer_hp_deg"] = float(np.sqrt(np.mean(hp**2)))
    row["yaw_peak_deg"] = float(abs(segment[:, 3]).max())
    row["phase_fraction"] = float(s[-1] / tr.path.total_length_m)
    if (
        stop["reason"] not in ("timeout", "settled")
        or row["rest_fault"]
        or phases[-1] < tr.duration_s - 0.0001
        or t[-1] < stop["motion_s"] + 2.989
    ):
        return row
    rest = trace[(t >= stop["motion_s"] + 2.1) & (t < stop["motion_s"] + 2.9)]
    if len(rest) < 78:
        raise ValueError("short static window")
    final = np.median(rest, axis=0)
    row.update(
        finished=True,
        settled=stop["reason"] == "settled",
        truth_end_mm=float(np.linalg.norm(final[1:3])),
        truth_end_deg=float(final[3]),
        f405_end_mm=float(np.linalg.norm(final[4:6])),
        rest_shift_mm=float(np.linalg.norm(final[1:3] - segment[-1, 1:3])),
        rest_peak_rpm=float(abs(rest[:, 13:16]).max()),
        terminal_error_mm=stop["terminal_error_mm"],
    )
    for key in ("f405", "truth"):
        speeds = [c[key + "_mps"] for c in row["crossings"]]
        if None in speeds:
            raise ValueError("completed run missing speed data")
        row[key + "_slower_peak_mps"] = min(speeds)
        row[key + "_exit_mm"] = max(c[key + "_lead_mm"] for c in row["crossings"])
    # 1.7 m/s is a separate transfer check. The optimizer only uses 2.0 m/s.
    limit = spec["constraints"]["v_max_mps"]
    row["both_fast"] = min(row["truth_slower_peak_mps"], row["f405_slower_peak_mps"]) >= limit
    row["returned"] = row["truth_end_mm"] <= CLOSURE_MM and abs(row["truth_end_deg"]) <= CLOSURE_DEG
    row["success"] = row["settled"] and row["returned"] and row["both_fast"]
    # Geometric cross-track, restricted to the nearby branch of the path.
    lateral = [cross_track(tr.path, v, x / 1000, y / 1000) for v, (x, y) in zip(s, truth, strict=True)]
    row["truth_cross_rms_mm"] = float(math.sqrt(np.mean(np.square(lateral))))
    return row


def lane_loss(row):
    """Dimensionless search aid. The physics and all terminal tolerances stay fixed."""
    if not row["finished"]:
        return 20.0 + 5.0 * (1.0 - row.get("phase_fraction", 0.0))
    speed = min(row["truth_slower_peak_mps"], row["f405_slower_peak_mps"])
    # Saturation prevents a single outlier from being worse than a guard stop.
    return (
        4.0 * (not row["settled"])
        + 2.0 * (not row["both_fast"])
        + 1.5 * (not row["returned"])
        + min(2.0, max(0.0, (row["target_mps"] - speed) / 0.05))
        + min(2.0, max(0.0, (row["peak_rpm"] - 610.0) / 20.0))
        + min(1.0, row["truth_cross_rms_mm"] / 60.0)
        + min(1.0, row["truth_peak_mm"] / 200.0)
        + min(2.0, row["truth_end_mm"] / 40.0)
        + min(1.0, abs(row["truth_end_deg"]) / 2.0)
        + min(1.0, abs(row["truth_exit_mm"]) / 150.0)
        + min(1.0, row["steer_hp_deg"] / 1.5)
        + min(1.0, row["rest_shift_mm"] / 25.0)
    )


def summarize(rows):
    """Failures always remain in denominators. No extrapolation after a stop."""
    if not rows:
        raise ValueError("empty panel")
    losses = [lane_loss(r) for r in rows]
    result = dict(
        runs=len(rows),
        hard_stops=sum(not r["finished"] for r in rows),
        timeouts=sum(r["reason"] == "timeout" for r in rows),
        **{
            key: sum(int(r[key]) for r in rows)
            for key in ("finished", "settled", "both_fast", "returned", "success")
        },
    )
    result.update(
        loss=float(np.mean(losses) + 0.35 * max(losses)), worst_case=rows[int(np.argmax(losses))]["case"]
    )
    for key in (
        "truth_exit_mm",
        "f405_peak_mm",
        "truth_peak_mm",
        "truth_end_mm",
        "truth_end_deg",
        "rest_shift_mm",
        "truth_cross_rms_mm",
        "peak_rpm",
        "steer_hp_deg",
        "truth_slower_peak_mps",
        "f405_slower_peak_mps",
        "motion_s",
    ):
        vals = [r[key] for r in rows if key in r and (r["finished"] or key in ("peak_rpm", "f405_peak_mm"))]
        if not vals:
            continue
        if key in ("truth_end_deg", "truth_exit_mm"):
            vals = np.abs(vals)
        result[key] = {
            "n": len(vals),
            "median": float(np.median(vals)),
            "worst": float(min(vals) if key.endswith("_mps") else max(vals)),
        }
    return result


def paired(reference, candidate):
    """Match identical physical scenarios. Use shared observed sections for tracking comparisons."""

    def by_case(rows):
        match = {r["case"]: r for r in rows}
        if len(match) != len(rows):
            raise ValueError("duplicated paired condition")
        return match

    a, b = by_case(reference), by_case(candidate)
    if not a or set(a) != set(b):
        raise ValueError("unpaired conditions")
    both = [k for k in a if a[k]["finished"] and b[k]["finished"]]
    out = {
        "runs": len(a),
        "both_finished": len(both),
        "new_stops": sum(a[k]["finished"] and not b[k]["finished"] for k in a),
        "avoided_stops": sum(not a[k]["finished"] and b[k]["finished"] for k in a),
        "gains": sum(not a[k]["success"] and b[k]["success"] for k in a),
        "losses": sum(a[k]["success"] and not b[k]["success"] for k in a),
    }

    def diff(keys, fn):
        delta = [fn(b[k]) - fn(a[k]) for k in keys]
        return (
            {
                "n": len(delta),
                "median": float(np.median(delta)),
                "worst": float(max(delta)),
                "improved": sum(v < 0 for v in delta),
            }
            if delta
            else {"n": 0}
        )

    for metric in ("truth_exit_mm", "truth_end_mm", "truth_cross_rms_mm", "rest_shift_mm", "steer_hp_deg"):
        out[metric] = diff(both, lambda r, m=metric: r[m])
    # Partial trajectories: compare only the approach to the first exit before any guard trip.
    key = "truth_approach_mm"
    common = [k for k in a if all(r["crossings"] and r["crossings"][0][key] is not None for r in (a[k], b[k]))]
    out[key] = diff(common, lambda r: r["crossings"][0][key])
    return out
