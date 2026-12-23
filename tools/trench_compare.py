# /// script
# requires-python = ">=3.11"
# dependencies = ["mcap", "numpy", "scipy", "matplotlib", "pyyaml"]
# ///
"""Compare offline blue four-trench R15 captures with Isaac Lab hold batches."""

import argparse
import csv
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ros2_ws/src/dsd_ros2"))
from simulation.isaac_sim.trench_lidar import LaserFeedback
from simulation.isaac_sim.trench_night_plan import LocalPlan, route
from tools import review_log
from tools.bagpack.mcap_reader import decode, raw
from tools.fullrate import bus_errors
from tools.fullrate.brake_replay import read_chunks
from tools.fullrate.identify_response import load, motor_heads, reference_at
from tools.link import dsd_link as link


def replay(args):
    """Rebuild the soft transform at send time, then select the active 20 ms knot."""
    lane, a, stop = args
    plan = LocalPlan(lane)
    laser = LaserFeedback(plan, lane)
    status = {}
    phase = np.asarray(stop["phase"])[:, 1]
    a = a[: len(phase)]
    lag = lane["pose_lag_ms"] // 10
    pose = a[np.maximum(0, np.arange(len(a)) - lag), 4:7].copy()
    pose[:, :2] *= 0.001
    pose[:, 2] = np.radians(pose[:, 2])
    frames, guard, angles = [], [], []
    for i, row in enumerate(a):
        laser.sense(i * 10, row[1] * 0.001, row[2] * 0.001, np.pi / 2 + np.radians(row[3]))
        laser.update(i * 10, pose[i], status)
        frames.append(plan.frame)
        r = plan.sample(phase[i])
        guard.append(np.hypot(r.x_m - pose[i, 0], r.y_m - pose[i, 1]) * 1000)
        angles.append(abs(np.degrees(np.angle(np.exp(1j * (pose[i, 2] - plan.frame[1]))))))
    if abs(max(guard) - stop["guard_mm"]) > 0.01 or abs(max(angles) - stop["guard_deg"]) > 0.001:
        raise ValueError(f"LiDAR replay mismatch: {max(guard)} vs {stop['guard_mm']}, {status}")
    # All accepted transport delays are <= 40 ms, before the +40.5 ms start.
    refs = []
    for p in phase:
        j = int(np.floor(p * 50))
        plan.frame = frames[2 * j]
        left, right = plan.sample(j * 0.02), plan.sample((j + 1) * 0.02)
        u = p * 50 - j
        x = complex(left.x_m, left.y_m)
        y = complex(right.x_m, right.y_m)
        v = complex(left.vx_mps, left.vy_mps)
        w = complex(right.vx_mps, right.vy_mps)
        refs.append(x + (y - x) * u * u * (3 - 2 * u) + 0.02 * u * (1 - u) * ((1 - u) * v - u * w))
    yaw = np.array([frames[2 * int(p * 50)][1] for p in phase])
    return phase, pose, np.asarray(refs), yaw


def batches(folder, config):
    for path in sorted(folder.glob("hold-*.csv")):
        with path.open() as f:
            rows = list(csv.DictReader(f))
        lanes = json.loads(path.with_suffix(".json").read_text())["lanes"]
        with np.load(path.with_suffix(".npz")) as data:
            meta = json.loads(str(data["meta"]))
            for i, (r, lane, a, stop) in enumerate(
                zip(rows, lanes, data["trace"], meta["closed"], strict=True)
            ):
                if r["case"] != lane["case"] or any(float(r[k]) != lane["trench"][k] for k in config):
                    raise ValueError(f"lane mismatch {path}:{i}")
                if (
                    r["ok"] == "True"
                    and lane["pose_lag_ms"] <= 10
                    and lane["lidar"]
                    and not lane["trench"].get("supply")
                    and not lane["mirrored"]
                    and all(float(r[k]) == v for k, v in config.items())
                ):
                    yield lane, a, stop


def lap_starts(status, start, cap):
    """Only adapter for the provisional /trial/status lap schema (Central µs)."""
    starts = {}
    for event in status:
        stamp = event.get("trajectory_start_us", event.get("start_us"))
        if stamp is not None and "lap" in event:
            starts[int(stamp)] = (event["lap"], float(event.get("cap", cap)))
    return [(s, *starts[s]) for s in sorted(starts)] or [(start, 1, cap)]


def measured(folder):
    (bag,) = folder.glob("*/*.mcap")
    status = [decode(name, b, enc) for _, topic, name, enc, b in raw(bag, "auto") if topic == "/trial/status"]
    meta = json.loads((folder / "fullrate/fullrate_capture.json").read_text())
    if {tuple(r["session"]) for r in status if r.get("session")} != {tuple(meta["binding"])}:
        raise ValueError("MCAP/fullrate boot or epoch missing or inconsistent")
    args = dict(s.split(":=", 1) for s in json.loads((folder / "session.json").read_text())["cmd"] if ":=" in s)
    if args.get("route") != "trench_four_smooth" or args.get("team") != "blue":
        raise ValueError("expected blue trench_four_smooth")
    speed = float(args["trench_speed"])
    accel, brake, cap = {1.5: (1.05, 0.78, 0.8), 2.0: (0.95, 0.65, 1.0)}[speed]
    capture = load(folder / "fullrate", require_motors=False)
    launch = folder / "launch.log"
    departures = re.findall(
        r"Measured departure (\([^)]*\)), yaw=([-+.0-9]+) deg", launch.read_text() if launch.exists() else ""
    )
    chunks = read_chunks(folder, capture.epoch)
    rows, _, _ = bus_errors.load(folder / "fullrate")
    starts = lap_starts(status, link.CHUNK.unpack_from(chunks[1])[2] + 20000, cap)
    for i, (start, lap, limit) in enumerate(starts):
        until = starts[i + 1][0] if i + 1 < len(starts) else np.inf
        s = capture.states
        s = s[(s[:, 0] >= (start if i else 0)) & (s[:, 0] < until) & (s[:, -1] > 0)]
        if len(s) < 3:
            raise ValueError(f"lap {lap}: missing RUN")
        config = {"speed": speed, "accel": accel, "brake": brake, "cap": limit}
        plan = route(**config) if speed == 2 else route(speed)
        # R15 starts from the measured map pose and returns to the fixed home.
        departure = None
        if len(departures) == len(starts):
            position, heading = departures[i]
            departure = (complex(position), np.radians(float(heading)))
            plan = type(plan)(speed, "blue", field_margin=True, map_start=departure)
        t = (s[:, 0] - start) * 1e-6
        refs = np.array([reference_at(r, chunks) for r in s])
        yaw = np.array([link.SEGMENT.unpack_from(chunks[int(seq)], link.CHUNK.size)[9] for seq in s[:, -1]])
        w = capture.wheels[np.searchsorted(capture.time, s[:, 0])]
        d = signals(plan, t, t, s[:, 1:4], refs, yaw, absolute=departure is not None)
        d["central_mps"] = np.hypot(*s[:, 4:6].T)
        d["steer_deg"] = w[:, :, 0] - w[:, :, 6]
        d["central_rpm"] = w[:, :, 3] - w[:, :, 7]
        # FR01 block heads timestamp the applied command, unlike held Central feedback.
        d["wheel_rpm"] = wheel_errors(capture, s[:, 0])
        can = diagnostics(rows, s, d)
        yield (
            {
                "trial": folder.name,
                "lap": lap,
                "config": config,
                "binding": meta["binding"],
                "reason": status[-1].get("reason") if i == len(starts) - 1 else None,
                "outcome": status[-1].get("phase") if i == len(starts) - 1 else None,
                "start_us": start,
                "run_start_us": int(s[0, 0]),
                "measured_departure": departure is not None,
                "can": can,
            },
            plan,
            d,
        )


def wheel_errors(capture, times):
    errors = np.full((len(times), 3), np.nan)
    for i, motor in enumerate(capture.motors):
        if motor is None:
            continue
        idx, rpm = motor_heads(capture, i)
        if len(idx):
            errors[:, i] = np.interp(
                times, capture.time[idx], capture.wheels[idx, i, 3] - rpm, left=np.nan, right=np.nan
            )
    return errors


def velocity(t, x, width=0.05):
    left, right = np.maximum(t[0], t - width / 2), np.minimum(t[-1], t + width / 2)
    return (np.interp(right, t, x) - np.interp(left, t, x)) / (right - left)


def signals(plan, t, phase, pose, refs, yaw, absolute=False):
    nominal = [plan.sample(p) for p in phase]
    path = np.array([r.position for r in nominal])
    v = np.array([r.velocity for r in nominal])
    # At rest retain the incoming tangent, including the last sample of each dwell.
    moving = np.flatnonzero(abs(v) > 1e-5)
    tangent = np.zeros_like(v)
    if len(moving):
        tangent = v[moving[np.maximum(0, np.searchsorted(moving, np.arange(len(v)), "right") - 1)]]
        tangent /= abs(tangent)
    else:
        tangent[:] = np.nan
    odom = pose[:, 0] + 1j * pose[:, 1]
    rotation = np.exp(1j * ((plan.heading if absolute else np.pi) - yaw))
    error = (odom - refs) * rotation
    field = path + error if absolute else plan.home + path + error
    fixed = field[0] + (odom - odom[0]) * rotation[0]
    local = error * tangent.conj() * 1000
    angle = np.angle(np.exp(1j * (pose[:, 2] - yaw)))
    return {
        "t": t,
        "phase": phase,
        "field": field,
        "ref_mps": abs(v),
        "distance": np.r_[0.0, np.cumsum(abs(np.diff(path)))],
        "along_mm": local.real,
        "cross_mm": local.imag,
        "position_mm": abs(error) * 1000,
        "yaw_deg": np.degrees(angle),
        "correction_mm": abs(field - fixed) * 1000,
        "speed_mps": abs(velocity(t, odom)),
        "turn_dps": np.degrees(velocity(t, np.unwrap(pose[:, 2]))),
    }


def simulated(job):
    lane, a, _ = job
    phase, pose, refs, yaw = replay(job)
    a = a[: len(phase)]
    d = signals(route(**lane["trench"]), a[:, 0], phase, pose, refs, yaw)
    d["wheel_rpm"] = a[:, 23:26] - a[:, 13:16]
    return d


LEGS = ["home-3", "3-4", "4-2", "2-1", "1-home"]


def diagnostics(rows, s, d):
    out = {}
    acceleration = velocity(d["t"], d["central_mps"], 0.2)
    heading = np.unwrap(np.angle(velocity(d["t"], d["field"], 0.1)))
    turning = np.degrees(velocity(d["t"], heading, 0.2))
    for unit in (1, 2, 3):
        samples = [r for r in rows if r["unit"] == unit and s[0, 0] <= r["us"] <= s[-1, 0]]
        if not samples:
            out[unit] = None
            continue
        fails = [r["tx_fail"] for r in samples]
        summary = {
            "samples": len(samples),
            "first_us": samples[0]["us"],
            "last_us": samples[-1]["us"],
            "tx_fail": [fails[0], fails[-1]],
            "max_age_ms": np.max([r["age"] for r in samples], axis=0).tolist(),
            "max_gap_ms": max(np.diff([r["us"] for r in samples]), default=0) / 1000,
            "central": [],
            "c620": [],
            "events": [],
        }
        out[unit] = summary
        for i, r in enumerate(samples):
            at = (r["us"] - s[0, 0]) * 1e-6
            prev = samples[i - 1] if i else None
            for j, name in enumerate(("central", "c620")):
                flags = (r["bus"] >> (2 * j)) & 3
                if not (r["tec"][j] or r["rec"][j] or flags):
                    continue
                intervals = summary[name]
                if not intervals or intervals[-1]["last_us"] != prev["us"] or r["us"] - prev["us"] > 40000:
                    intervals.append({"start_s": at, "tec": 0, "rec": 0, "passive": False, "off": False})
                b = intervals[-1]
                b.update(
                    last_us=r["us"],
                    end_s=at,
                    tec=max(b["tec"], r["tec"][j]),
                    rec=max(b["rec"], r["rec"][j]),
                    passive=b["passive"] or bool(flags & 2),
                    off=b["off"] or bool(flags & 1),
                )
            if (
                any(r["tec"])
                or any(r["rec"])
                or r["bus"]
                or r["errors"]
                or r["flags"] & 64
                or (prev and prev["tx_fail"] != r["tx_fail"])
            ):
                k = np.argmin(abs(s[:, 0] - r["us"]))
                p = d["field"][k]
                summary["events"].append(
                    {
                        "run_s": at,
                        "us": r["us"],
                        "tec": r["tec"],
                        "rec": r["rec"],
                        "bus": r["bus"],
                        "errors": r["errors"],
                        "tx_fail": r["tx_fail"],
                        "age_ms": r["age"],
                        "current_a": [v * 20 / 16384 for v in r["feedback"]],
                        "speed_mps": d["central_mps"][k],
                        "stale": bool(r["flags"] & 64),
                        "path_turn_dps": turning[k],
                        "accel_mps2": acceleration[k],
                        "yaw_dps": d["turn_dps"][k],
                        "distance_m": d["distance"][k],
                        "xy_m": [p.real, p.imag],
                        "timber_dx_m": p.real - 5.038,
                        "nearest_bay": (3, 4, 2, 1)[
                            np.argmin(abs(p.imag - np.array([2.481, 0.519, 4.443, 6.405])))
                        ],
                        "direction": "in" if np.cos(heading[k]) < 0 else "out",
                    }
                )
    return out


def crossings(t, x):
    """Extend trench_ramp.passage to interrupted traces, using estimated field X."""
    inside = x <= 5.038
    ids = np.flatnonzero(inside[:-1] != inside[1:])
    stamps = t[ids] + (5.038 - x[ids]) * np.diff(t)[ids] / np.diff(x)[ids]
    out = {}
    for i, stamp in enumerate(stamps[:8]):
        bay = (3, 4, 2, 1)[i // 2]
        key = f"bay{bay}"
        if stamp >= t[0] + 0.025 and stamp <= t[-1] - 0.025:
            v = (np.interp(stamp + 0.025, t, x) - np.interp(stamp - 0.025, t, x)) / 0.05
            out[key + (".out_mps" if i % 2 else ".in_mps")] = v if i % 2 else -v
        if i % 2:
            out[key + ".inside_s"] = stamp - stamps[i - 1]
    return out


def brakes(plan):
    t = np.arange(0, plan.duration, 0.01)
    v = np.array([abs(plan.sample(x).velocity) for x in t])
    changes = np.diff(np.r_[False, np.diff(v) < -0.0005, False].astype(int))
    for i, j in zip(np.where(changes == 1)[0], np.where(changes == -1)[0]):
        if j - i >= 20:
            yield t[i], t[j]


CURVES = ["along_mm", "cross_mm", "yaw_deg", "speed_mps", "correction_mm"]


def metrics(d, plan, end, braking):
    # Compare precisely the same portion, including a partially completed leg.
    phase = d["phase"]
    mask = phase <= end if end < plan.duration else np.ones(len(phase), bool)
    result = crossings(d["t"][mask], d["field"].real[mask])
    if end < plan.duration:
        for key in ("position_mm", "yaw_deg"):
            result["cut." + key] = abs(np.interp(end, phase, d[key]))
    if end >= plan.duration:
        result["home.terminal_mm"] = d["position_mm"][-1]
        result["home.terminal_deg"] = abs(d["yaw_deg"][-1])
    for j, (key, start) in enumerate(zip(LEGS, plan.starts)):
        select = mask & (phase >= start) & (phase < (plan.starts + [np.inf])[j + 1])
        if not select.any():
            continue
        for name in [*CURVES, "position_mm"]:
            if np.isfinite(d[name][select]).all():
                result[key + "." + name] = abs(d[name][select]).max()
        for name in ("wheel_rpm", "steer_deg", "central_rpm"):
            if name in d:
                for unit, series in enumerate(d[name][select].T, 1):
                    if np.isfinite(series).any():
                        result[f"{key}.u{unit}_{name}"] = np.sqrt(np.nanmean(series**2))
    for a, b in braking:
        if b <= end:
            va, vb = np.interp([a, b], phase, d["speed_mps"])
            result[f"brake{a:.2f}-{b:.2f}.decel_mps2"] = (va - vb) / (b - a)
    return result


def band(values):
    return [np.min(values), np.median(values), np.max(values)]


def compare(real, sims):
    bands, outside = {}, []
    # Dimensionless presentation scales, not acceptance criteria.
    scales = {"mm": 60, "deg": 5, "mps": 1, "s": 1, "mps2": 1, "rpm": 100}
    for key, value in real.items():
        if not sims or not all(key in sim for sim in sims):
            continue
        lo, _mid, hi = bands[key] = band([sim[key] for sim in sims])
        delta = value - np.clip(value, lo, hi)
        if delta:
            outside.append(
                {
                    "metric": key,
                    "measured": value,
                    "band": bands[key],
                    "delta": delta,
                    "score": abs(delta) / scales[key.split("_")[-1]],
                }
            )
    return bands, sorted(outside, key=lambda r: -r["score"])


def plot(axes, report, d, sims, plan):
    end = min(plan.duration, d["phase"][-1])
    grid = np.arange(0, end, 0.01)
    for ax, key in zip(axes, CURVES):
        if sims:
            lines = [np.interp(grid, s["phase"], s[key]) for s in sims]
            lo, mid, hi = np.percentile(lines, [0, 50, 100], axis=0)
            ax.fill_between(grid, lo, hi, color="#9cc9ef", alpha=0.8)
            ax.plot(grid, mid, lw=1, color="#165e9c", label=f"Isaac median + range (n={len(sims)})")
        ax.plot(d["phase"], d[key], lw=0.95, color="#bc4e19", label="Robot")
        for start, leg in zip(plan.starts, LEGS):
            if start < end:
                ax.axvline(start, color="0.6", lw=0.6, ls=":")
                if ax is axes[0]:
                    ax.text(start + 0.2, 0.04, leg, transform=ax.get_xaxis_transform(), fontsize=8)
        for unit in report["can"].values():
            if unit:
                for b in unit["central"] + unit["c620"]:
                    ax.axvline((b["last_us"] - report["start_us"]) * 1e-6, color="#a00559", lw=1.5)
        ax.grid(alpha=0.18)
        ax.set_ylabel(key.replace("_", " "))
        ax.set_xlim(0, max(plan.duration, d["phase"][-1]))
    name = report["trial"].split("_")[-2] if "_" in report["trial"] else report["trial"]
    axes[0].set_title(
        f"{name}   lap {report['lap']}   {report['outcome']}   " + (" " if sims else "no matched simulation")
    )
    axes[0].legend(fontsize=8, loc="upper right", ncol=2)
    axes[-1].set_xlabel("Route phase (s)   /   magenta = sampled CAN event")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trials", nargs="+")
    parser.add_argument("--sim", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if not list(args.sim.glob("hold-*.csv")):
        parser.error("missing hold batches")
    folders = [review_log.unsealed(review_log.resolve(key, review_log.roots())) for key in args.trials]
    if any(args.out.resolve().is_relative_to(p.resolve()) for p in [args.sim, *folders]):
        parser.error("output must be outside the inputs")
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    runs = [run for folder in folders for run in measured(folder)]
    fig, axes = plt.subplots(
        len(CURVES), len(runs), figsize=(8 * len(runs), 11), sharex="col", squeeze=False, layout="constrained"
    )
    reports, cache = [], {}
    for column, (report, plan, d) in enumerate(runs):
        config = report["config"]
        key = tuple(config.values())
        if key not in cache:
            jobs = list(batches(args.sim, config))
            print("Loading", config, "matched", len(jobs), flush=True)
            with ProcessPoolExecutor(args.workers) as pool:
                cache[key] = list(pool.map(simulated, jobs))
        sims = cache[key]
        end = d["phase"][-1]
        braking = list(brakes(plan))
        real = metrics(d, plan, end, braking)
        bands, outside = compare(real, [metrics(s, plan, end, braking) for s in sims])
        peaks = {k: abs(d[k]).max() for k in ("position_mm", "yaw_deg", "central_mps")}
        report.update(
            peak=peaks,
            observed_s=(d["t"][-1] - d["t"][0]),
            phase_end_s=end,
            measured=real,
            matched=len(sims),
            missing_wheel_units=[i + 1 for i, w in enumerate(d["wheel_rpm"].T) if not np.isfinite(w).any()],
            sim_steer_command_deg=None,
            sim_min_median_max=bands,
            outside=outside,
        )
        reports.append(report)
        print(
            report["trial"],
            f"lap {report['lap']} {report['outcome']} {end:.3f}s",
            " ".join(f"{k}={v:.4f}" for k, v in peaks.items()),
        )
        if report["missing_wheel_units"]:
            print("missing FR01 units", report["missing_wheel_units"])
        for unit, can in report["can"].items():
            print(
                "drive",
                unit,
                "missing"
                if not can
                else f"n={can['samples']} gap={can['max_gap_ms']:.1f}ms tx_fail={can['tx_fail']} age_ms={can['max_age_ms']}",
            )
            if can:
                for name in ("central", "c620"):
                    for interval in can[name]:
                        print(name, json.dumps(interval))
                for event in can["events"][:3]:
                    print(json.dumps(event))
        for row in outside[:5]:
            print(f"{row['metric']} {row['measured']:.3f} vs {np.round(row['band'], 3)} Δ{row['delta']:+.3f}")
        plot(axes[:, column], report, d, sims, plan)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "comparison.json").write_text(json.dumps(reports, indent=2, allow_nan=False) + "\n")
    fig.savefig(args.out / "comparison.png", dpi=150)


if __name__ == "__main__":
    main()
