"""Offline field scores for outer-frame speed cycles and R0.8 figure eights.

A recovery recorded under a new Options request is never a return leg.
Use python -m tools.localization.outer_trial_score MAP RUN... --output FILE.
"""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from tools.linux.path_planner import LineSegment, plan_from_dict
from tools.linux.runlog import decode_rx, decode_tx
from tools.localization.f405_field_drift import read_trial
from tools.localization.outer_cycle_score import (
    clock_stats,
    closing,
    counts_check,
    coverage,
    relative_mm,
    stop_pose,
)
from tools.localization.outer_frame_map import level_scans, load_dimensions, observe
from tools.localization.scan_map import relative, wrap


def sample(t, series, limit=0.06):
    """Interpolate between observed timestamps only. Never bridge hidden walls."""
    j = np.searchsorted(series[:, 0], t)
    if j < len(series) and series[j, 0] == t:
        return series[j, 1:].copy()
    if j == 0 or j == len(series) or series[j, 0] - series[j - 1, 0] > limit:
        raise ValueError("missing sample near requested time")
    a, b = series[j - 1 : j + 1]
    return a[1:] + (b[1:] - a[1:]) * ((t - a[0]) / (b[0] - a[0]))


def mm(start, pose):
    p = relative(start, pose)
    p[2] = np.degrees(wrap(p[2]))
    return p


def terminal_state(feedback, end, cfg):
    """Conservative inference for logs predating an explicit settle reason."""
    if end is None:
        return "no_end_event"
    if not (end.get("settling") and end.get("done")):
        return "unknown"
    # A native end event in settling can only mean hold or timeout. The
    # decimated feedback can miss the first ~50 ms. Respect trace rounding.
    if end["pos_err_mm"] - 0.005 > cfg.get("end_pos_tol_m", 0.006) * 1000 or abs(
        end["yaw_err_deg"]
    ) - 0.0005 > cfg.get("end_yaw_tol_deg", 0.8):
        return "timeout"
    inside = end["pos_err_mm"] <= cfg.get("end_pos_tol_m", 0.006) * 1000 and abs(
        end["yaw_err_deg"]
    ) <= cfg.get("end_yaw_tol_deg", 0.8)
    entries = [r for r in feedback if r.get("settling")]
    if not entries:
        return "unknown"
    # First settling record can lag the transition by up to one trace period.
    elapsed = end["t"] - entries[0]["t"]
    limit = cfg.get("settle_timeout_s", 1.0)
    gap = max(np.diff([r["t"] for r in feedback] + [end["t"]]))
    if inside and elapsed + gap < limit:
        return "settled"
    if elapsed >= limit and any(
        r["t"] > end["t"] - cfg.get("end_settle_s", 0.05)
        and (
            r["pos_err_mm"] > cfg.get("end_pos_tol_m", 0.006) * 1000
            or abs(r["yaw_err_deg"]) > cfg.get("end_yaw_tol_deg", 0.8)
        )
        for r in entries
    ):
        return "timeout"
    return "timeout_or_hold" if elapsed >= limit else "unknown"


def centered_speed(capture_s, xy_mm, window_s):
    """Use device time for velocity. Leave partial or gapped windows unscored."""
    dt = np.diff(capture_s)
    if not window_s > 0 or np.any(dt <= 0) or not np.all(np.isfinite(capture_s)):
        raise ValueError("invalid speed window or acquisition clock")
    lo, hi = capture_s - window_s / 2, capture_s + window_s / 2
    delta = np.column_stack([np.interp(hi, capture_s, v) - np.interp(lo, capture_s, v) for v in xy_mm.T])
    speed = np.linalg.norm(delta, axis=1) / (1000 * window_s)
    # Nominal 0x304 period is 10 ms. Do not count a dropout as time at speed.
    bad = np.r_[0, np.cumsum(dt > 0.015)]
    left = np.maximum(np.searchsorted(capture_s, lo, side="right") - 1, 0)
    right = np.minimum(np.searchsorted(capture_s, hi), len(capture_s) - 1)
    speed[(lo < capture_s[0]) | (hi > capture_s[-1]) | (bad[right] != bad[left])] = np.nan
    return speed


def longest_span(capture_s, mask):
    """Start and last sample indices, without interpolating threshold crossings."""
    indices = np.flatnonzero(mask)
    if not len(indices):
        return None
    groups = np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1)
    return max(((a[0], a[-1]) for a in groups), key=lambda ij: capture_s[ij[1]] - capture_s[ij[0]])


def crossing_speeds(spec, feedback, poses, start, end, trace=None):
    """Find the two straight sections after blending. Phase follows curve slowdown."""
    trajectory = plan_from_dict(spec)
    lines = [s for s in trajectory.path.segments if isinstance(s, LineSegment) and s.s1 - s.s0 > 0.5]
    phase, stamp = np.array([(r["phase_s"], r["t"]) for r in feedback if not r["settling"]]).T
    if len(lines) != 2 or np.any(np.diff(phase) <= 0) or np.any(np.diff(stamp) <= 0):
        raise ValueError("expected two crossing lines and strictly increasing phase")
    host, capture = poses[:, 0], poses[:, 1] / 1e6
    speeds = {ms: centered_speed(capture, poses[:, 2:4], ms / 1000) for ms in (100, 200)}
    if trace:
        moving = (host >= start) & (host <= end)
        np.savetxt(
            trace,
            np.c_[host - start, *speeds.values()][moving],
            delimiter=",",
            header="t_s,f405_100ms_mps,f405_200ms_mps",
            comments="",
            fmt="%.7f",
        )
    results = []
    for segment in lines:
        limits = np.interp([segment.s0, segment.s1], trajectory.s_grid, trajectory.t_grid)
        if phase[0] > limits[0] or phase[-1] < limits[1]:
            raise ValueError("incomplete crossing")
        lo, hi = np.interp(limits, phase, stamp)
        row = {"start_s": lo - start, "end_s": hi - start, "length_m": segment.s1 - segment.s0}
        for ms, speed in speeds.items():
            # Require the complete difference window to lie on the straight.
            half = ms / 2000
            valid = (capture >= np.interp(lo, host, capture) + half) & (
                capture <= np.interp(hi, host, capture) - half
            )
            if not np.any(valid) or not np.isfinite(speed[valid]).all():
                raise ValueError("missing F405 data on crossing")
            span = longest_span(capture, valid & (speed >= 2.0))
            row[f"window_{ms}ms"] = {
                "peak_mps": np.max(speed[valid]),
                "longest_at_2_ms": 1000 * (capture[span[1]] - capture[span[0]]) if span else 0.0,
                "first_last_s": [host[j] - start for j in span] if span else None,
            }
        results.append(row)
    return results


def position_hold(rows, cfg):
    """Upper bound on the final in-tolerance hold, using each host input.

    Unlike trajectory_fb (decimated), the input is logged at every host tick.
    The last tick occurs after the end event in the same iteration.
    """
    latest = origin = end = trace = None
    timeline = []
    for r in rows:
        rec = r.get("odom_rec", {})
        if rec.get("id") == "0x304":
            value = rec["value"]
            latest = np.array([value["x_mm"], value["y_mm"]])
        if r.get("event") == "float_step" and r["index"] == 1:
            origin = latest
        if origin is None:
            continue
        if r.get("event") in ("trajectory_fb", "trajectory_step_end") and r["settling"]:
            trace = r
            if r["event"] == "trajectory_step_end":
                end = r
        if "input" not in r:
            continue
        error = float(np.linalg.norm(latest - origin))
        if trace and abs(trace["pos_err_mm"] - error) > 0.011:
            raise ValueError("terminal data not consistent with the recorded host pose")
        trace = None
        timeline.append((r["t"], error))
        if end:
            break
    if not end or not timeline or abs(timeline[-1][0] - end["t"]) > 0.01:
        raise ValueError("missing last host input")
    limit = cfg.get("end_pos_tol_m", 0.006) * 1000
    n = len(timeline)
    while n and timeline[n - 1][1] <= limit:
        n -= 1
    if n == 0:
        raise ValueError("no approach to the finish")
    return {
        "position_hold_ms": 1000 * (timeline[-1][0] - timeline[n][0]) if n < len(timeline) else 0.0,
        "last_outside_ms_before_end": 1000 * (timeline[-1][0] - timeline[n - 1][0]),
        "last_outside_mm": timeline[n - 1][1],
    }


def wheel_data(rows, start, end, rest_end):
    cmd, state, pairs = [[] for _ in range(3)], [[] for _ in range(3)], {}
    since = start - 0.2
    bad = 0
    for r in rows:
        t = r.get("t", -1.0)
        if not since <= t < rest_end:
            continue
        if r.get("tx_id") in ("0x231", "0x232", "0x233"):
            j = int(r["tx_id"][-1]) - 1
            raw = bytes.fromhex(r["data"])
            _, v = decode_tx(0x231 + j, raw)
            c = (t, v["steer_deg"], v["wheel_rpm"])
            cmd[j].append(c)
            pairs[(j, raw[:16], v["seq"])] = c
        if r.get("id") in ("0x2b1", "0x2b2", "0x2b3"):
            j = int(r["id"][-1]) - 1
            raw = bytes.fromhex(r["data"])
            _, v = decode_rx(0x2B1 + j, raw)
            if v["validity"] != 31 or v["errors"]:
                bad += int(t >= start)
                continue
            c = pairs.get((j, raw[:16], v["applied_seq"]))
            if c is None:
                if t >= start:
                    raise ValueError("unmatched applied sequence")
                continue
            state[j].append([t, v["steer_deg"], v["wheel_rpm"], *c])
    out = []
    for j in range(3):
        a, c = np.array(state[j]), np.array(cmd[j])
        x = a[(a[:, 0] >= start) & (a[:, 0] < end)]
        y = c[(c[:, 0] >= start) & (c[:, 0] < end)]
        if len(y) < 2 or len(x) < 2 or np.max(np.diff(np.r_[start, x[:, 0], end])) > 0.065:
            raise ValueError("insufficient wheel data")
        v = {
            "unit": j + 1,
            "command_abs_rpm": max(abs(y[:, 2])),
            "measured_abs_rpm": max(abs(x[:, 2])),
            "max_gap_ms": 1000 * max(np.diff(x[:, 0])),
            "median_applied_age_ms": 1000 * np.median(x[:, 0] - x[:, 3]),
        }
        for title, q in [("first_second", x[x[:, 0] < start + 1]), ("motion", x)]:
            err = q[:, 1:3] - q[:, 4:6]
            err[:, 0] = (err[:, 0] + 180) % 360 - 180
            v[title] = {
                "applied_rms_deg_rpm": np.sqrt(np.mean(err**2, axis=0)),
                "applied_max_deg_rpm": np.max(np.abs(err), axis=0),
            }
        if rest_end - end >= 2.9:
            z = c[c[:, 0] >= end]
            if len(z) < 2 or np.max(np.diff(np.r_[end, z[:, 0], rest_end])) > 0.06:
                raise ValueError("missing rest commands")
            b = a[a[:, 0] >= z[0, 0]]
            above = b[abs(b[:, 2]) >= 5]
            v["rest"] = {
                "command_abs_rpm": max(abs(z[:, 2])),
                "command_span_deg": np.ptp(z[:, 1]),
                "max_steer_deviation_from_first_deg": max(abs(b[:, 1] - z[0, 1])),
                "peak_signed_rpm": b[np.argmax(abs(b[:, 2])), 2],
                "last_above_5rpm_s": above[-1, 0] - z[0, 0] if len(above) else None,
                "signed_turns": np.sum(np.diff(b[:, 0]) * (b[1:, 2] + b[:-1, 2]) / 120),
            }
        out.append(v)
    return {"invalid_or_error_samples": bad, "wheels": out}


def field_score(folder, map_path, traces=None):
    level_scans(folder)
    dims = load_dimensions(map_path)
    anchor = np.array(json.loads(map_path.read_text())["A_xy_m_yaw_rad"])
    plan = json.loads((folder / "plan.json").read_text())
    speed = plan.get("kind", "").startswith("outer_speed_")
    spec = (plan["legs"][0] if speed else plan)["trajectory"]
    if not speed and spec.get("route") not in ("figure_eight_r080", "figure_eight_tangents"):
        raise ValueError("unexpected trial type")
    trial = read_trial(folder / "manual.jsonl")
    rows = [json.loads(line) for line in (folder / "manual.jsonl").open()]
    events = [r for r in rows if "event" in r]
    steps = [r for r in events if r["event"] == "float_step"]
    (stop,) = [r for r in events if r["event"] == "manual_end"]
    if sum(r["event"] == "manual_power_requested" for r in events) != 1:
        raise ValueError("expected one operator start")
    expected = ["rest", "trajectory", "rest"] + (["trajectory", "rest"] if speed else [])
    if (
        not 2 <= len(steps) <= len(expected)
        or [s["index"] for s in steps] != list(range(len(steps)))
        or [s["kind"] for s in steps] != expected[: len(steps)]
    ):
        raise ValueError("invalid trial step order")
    complete = (
        stop["reason"] == "float profile completed"
        and len(steps) == len(expected)
        and sum(r["event"] == "float_profile_done" for r in events) == 1
    )
    begin = steps[1]["t"]
    zero = next(r["t"] for r in rows if r.get("tx_id") == "0x21" and r["t"] >= begin)
    ends = [r for r in events if r["event"] == "trajectory_step_end"]
    if [x["index"] for x in ends] != list(range(1, len(steps) - 1, 2)) or any(not x["done"] for x in ends):
        raise ValueError("ambiguous trajectory ending")
    first = ends[0] if ends else None
    last = first["t"] if first else stop["t"]
    fbs = [r for r in events if r["event"] == "trajectory_fb" and begin <= r["t"] <= last]
    result = {
        "trial": folder.name,
        "kind": plan.get("kind", spec["route"]),
        "plan_sha256": hashlib.sha256((folder / "plan.json").read_bytes()).hexdigest(),
        "cap_rpm": spec["constraints"]["wheel_max_rpm"],
        "reason": stop["reason"],
        "completed": complete,
        "terminal": terminal_state(fbs, first, spec["follower"]),
        "duration_s": last - begin,
        "commit_offset_ms": 1000 * (zero - begin),
        "pos_peak_mm": max(x["pos_err_mm"] for x in fbs),
        "yaw_peak_deg": max(abs(x["yaw_err_deg"]) for x in fbs),
        "terminal_pos_mm": (first or fbs[-1])["pos_err_mm"],
        "terminal_yaw_err_deg": (first or fbs[-1])["yaw_err_deg"],
        "coverage": coverage(folder, begin, stop["t"] - 0.03),
        "lidar_motion": clock_stats(folder / "lidar.jsonl", begin, last),
    }
    rest_end = min(last + 2.95, stop["t"], steps[3]["t"] if len(steps) > 3 else np.inf)
    result.update(wheel_data(rows, begin, last, rest_end))
    p = trial.poses[:, [0, 2, 3, 4]]
    counts = trial.counts[:, [0, 2, 3, 4]].copy()
    counts[:, 1:] = np.unwrap(counts[:, 1:], period=2**32, axis=0)
    t = np.array([s[0] for s in trial.scans])
    rows_in = (t >= steps[0]["t"] + 0.5) & (t < stop["t"])
    ranges = [trial.scans[j][1] for j in np.flatnonzero(rows_in)]
    t = t[rows_in]
    poses = observe(ranges, trial.angles).poses(dims)
    start = (steps[0]["t"] + 0.65, steps[0]["t"] + 2.55)
    s0 = trial.rest(*start)
    m0, _ = stop_pose(t, poses, start)
    result["start_from_A_mm_deg"] = relative_mm(anchor, m0)
    result["F405_first_second_mm_deg"] = mm(s0.pose, sample(zero + 1, p))
    result["counts_first_second"] = sample(zero + 1, counts) - sample(zero, counts)
    if len(steps) >= 3:
        r = steps[2]["t"]
        if rest_end - r < 2.9:
            raise ValueError("incomplete first rest")
        rest = trial.rest(r + 2.1, r + 2.9)
        old = p[p[:, 0] < r][-1, 1:]
        after = mm(s0.pose, rest.pose)
        goal = spec["waypoints"][-1]
        q = counts[counts[:, 0] < r][-1, 1:]
        final = np.median(counts[(counts[:, 0] > r + 2.1) & (counts[:, 0] < r + 2.9), 1:], axis=0)
        result["rest"] = {
            "f405_change_body_mm_deg": mm(old, rest.pose),
            "f405_endpoint_mm_deg": after,
            "J4_J5_J6_delta": final - q,
            "residual_mm": np.linalg.norm(after[:2] - 1000 * np.array([goal["x_m"], goal["y_m"]])),
        }
        far = poses[(t >= r + 2.1) & (t < r + 2.9)]
        result["rest"]["valid_wall_samples_X_Y_yaw"] = np.isfinite(far).sum(axis=0)
    if complete:
        e = steps[-1]["t"]
        final = (e + 0.65, e + 2.55)
        s1 = trial.rest(*final)
        m1, _ = stop_pose(t, poses, final)
        result["closure"] = closing(s0, s1, m0, m1)
        result["end_from_A_mm_deg"] = relative_mm(anchor, m1)
        result["counts"] = counts_check(trial, [start, final])
        result["end_pose_p95_deg"] = max(
            np.nanpercentile(abs(np.degrees(poses[(t > lo) & (t < hi), 2] - m[2])), 95)
            for (lo, hi), m in [(start, m0), (final, m1)]
        )
    if not speed:
        if spec["route"] == "figure_eight_tangents" and complete:
            trace = traces / (folder.name + "-speed.csv") if traces else None
            result["crossings"] = crossing_speeds(spec, fbs, trial.poses, begin, last, trace)
        if complete:
            hold = position_hold(rows, spec["follower"])
            result["terminal_detail"] = hold
            if result["terminal"] == "timeout_or_hold" and hold["position_hold_ms"] < 1000 * spec[
                "follower"
            ].get("end_settle_s", 0.05):
                result["terminal"] = "timeout"
        timed = np.c_[t - zero, poses]

        # First second only. During the far loop X cannot be observed reliably.
        def at(ts):
            v = sample(ts, timed)
            if not np.isfinite(v).all():
                raise ValueError("unknown map coordinate at comparison point")
            return relative_mm(m0, v)

        result["first_second_lidar_mm_deg"] = [at(ti) for ti in (0.975, 1.0, 1.025)]
        result["first_second_lidar_valid_scans"] = int(
            np.sum((t >= zero) & (t <= zero + 1) & np.isfinite(poses).all(axis=1))
        )
        j = np.searchsorted(counts[:, 0], zero + 1.0)
        result["counts_one_sample_span"] = abs(counts[j, 1:] - counts[j - 1, 1:])
        # Keep Y in map axes while X is unobservable, because the A axes are
        # rotated. A body-frame Y displacement would need both coordinates.
        move = (t >= zero) & (t < last)
        ok = np.isfinite(poses[move])
        result["valid_map_X_Y_yaw_motion"] = ok.sum(axis=0)
        if traces:
            q = np.column_stack([np.interp(t, p[:, 0], axis) for axis in p[:, 1:].T])
            od = relative(s0.pose, q)
            a = m0[2]
            rot = np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
            aligned = od[:, :2] @ rot
            wall = (poses[:, :2] - m0[:2]) * 1000
            np.savetxt(
                traces / (folder.name + "-walls.csv"),
                np.c_[t - zero, wall, aligned, np.degrees(poses[:, 2] - m0[2]), np.degrees(od[:, 2])],
                header="t_s,map_x_mm,map_y_mm,f405_map_x_mm,f405_map_y_mm,map_yaw_deg,f405_yaw_deg",
                comments="",
                delimiter=",",
                fmt="%.6f",
            )
    return result


def serial(x):
    return x.tolist() if isinstance(x, np.ndarray) else x.item()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map", type=Path)
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trace-dir", type=Path)
    args = parser.parse_args()
    if args.trace_dir:
        args.trace_dir.mkdir(parents=True, exist_ok=True)
    data = {
        "map_sha256": hashlib.sha256(args.map.read_bytes()).hexdigest(),
        "runs": [field_score(f, args.map, args.trace_dir) for f in args.folders],
    }
    args.output.write_text(json.dumps(data, indent=2, allow_nan=False, default=serial) + "\n")


if __name__ == "__main__":
    main()
