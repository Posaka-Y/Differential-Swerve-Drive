"""Compare recorded figure-eight steering to two host bridges. No device access.

Run with this folder on PYTHONPATH and the two trusted RC libraries as
arguments. This diagnosis holds field feedback fixed, so the counterfactual
is a command comparison only. It does not predict a closed-loop finish.
"""

import argparse
import ctypes as ct
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from path_planner import plan_from_dict
from runlog import decode_rx, decode_tx
from scipy.signal import butter, sosfiltfilt
from trajectory_follower import TrajectoryFollower

# Geometry in the Dec 11/13 grounded trials, including the heading convention.
MODULES = (60.0, 300.0, 180.0)
WHEEL_SIGNS = np.array([1.0, -1.0, -1.0])


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rms(v):
    return np.sqrt(np.mean(np.square(v), axis=0))


def angle_error(a, b):
    return (a - b + 180) % 360 - 180


def highpass(grid_angles, cutoff=3.0):
    """Same 50 Hz zero-phase, 3rd-order Butterworth as the Dec 11 review."""
    return sosfiltfilt(butter(3, cutoff, "highpass", fs=50, output="sos"), grid_angles, axis=0)


def interp(grid, t, values):
    if t[0] > grid[0] or t[-1] < grid[-1] or np.any(np.diff(t) <= 0):
        raise ValueError("incomplete or unordered angle series")
    return np.stack([np.interp(grid, t, x) for x in values.T], axis=-1)


def reversal(t, angles, start=1.2, stop=1.5):
    """Largest backwards excursion while nominal heading increases near 1.3 s."""
    keep = (t >= start) & (t <= stop)
    t, a = t[keep], angles[keep]
    if len(t) < 6:
        raise ValueError("not enough samples for reversal")
    j = int(np.argmax(np.maximum.accumulate(a) - a))
    i = int(np.argmax(a[: j + 1]))
    return {"deg": float(a[i] - a[j]), "from_s": float(t[i]), "to_s": float(t[j])}


class Bridge:
    def __init__(self, path):
        self.lib = ct.CDLL(str(path.resolve()))
        p, fp, f = ct.c_void_p, ct.POINTER(ct.c_float), ct.c_float
        self.lib.rc_create.argtypes = [ct.c_uint64]
        self.lib.rc_create.restype = p
        for name, args in [("rc_destroy", [p]), ("rc_seed", [p, fp]), ("rc_set_module_angles", [p, fp])]:
            function = getattr(self.lib, name)
            function.argtypes = args
            function.restype = None
        self.lib.rc_targets.argtypes = [p, f, f, f, fp, f, fp]
        self.lib.rc_targets.restype = ct.c_int

    def replay(self, seed, inputs, feedback, dt):
        ctx = self.lib.rc_create(1)
        if not ctx:
            raise ValueError("cannot initialize host steering")
        try:
            self.lib.rc_set_module_angles(ctx, (ct.c_float * 3)(*MODULES))
            self.lib.rc_seed(ctx, (ct.c_float * 3)(*seed))
            out = (ct.c_float * 12)()
            result = []
            for cmd, state, step in zip(inputs, feedback, dt, strict=True):
                if self.lib.rc_targets(ctx, *cmd, (ct.c_float * 6)(*state), step, out) != 1:
                    raise ValueError("host bridge rejected replay")
                result.append(list(out))
            return np.array(result).reshape(-1, 3, 4)
        finally:
            self.lib.rc_destroy(ctx)


def samples(folder):
    """Pair by sequence within the one boot/epoch. Preserve host processing order."""
    stamps, poses, feedback, traces = [], [], [], []
    last_cmd, measured, pose, prev = {}, {}, None, None
    sent, states, commands = {}, [[], [], []], [[], [], []]
    trace = begin = settle = end = prior = generation = seed = None
    for row in map(json.loads, (folder / "manual.jsonl").read_text().splitlines()):
        event = row.get("event")
        if event == "float_step" and row["kind"] == "trajectory":
            if begin is not None or row["index"] != 1 or len(last_cmd) != 3:
                raise ValueError("expected one trajectory after a stationary start")
            begin = row["t"]
            seed = np.array([last_cmd[j] for j in range(3)])
            prior = prev
        if event == "trajectory_step_end":
            if not row["done"] or row["index"] != 1 or end is not None:
                raise ValueError("unexpected trajectory end")
            end = row["t"]
        if event == "trajectory_fb":
            trace = row
            if settle is None and row["settling"]:
                settle = row["t"]
        rec = row.get("odom_rec", {})
        if rec.get("id") == "0x304":
            v = rec["value"]
            pose = SimpleNamespace(**{k: v[k] for k in ("x_mm", "y_mm", "yaw_deg", "validity")})
        if "input" in row:
            prev = row["t"]
            if row.get("mode") == "trajectory" and begin and end is None:
                if len(measured) != 3 or pose is None or any(prev - s[0] > 0.065 for s in measured.values()):
                    raise ValueError("incomplete feedback")
                stamps.append(prev)
                poses.append(pose)
                feedback.append([measured[j][k] for k in (1, 2) for j in range(3)])
                traces.append(trace)
                trace = None
        if row.get("tx_id") in ("0x231", "0x232", "0x233"):
            j = int(row["tx_id"][-1]) - 1
            raw = bytes.fromhex(row["data"])
            _, v = decode_tx(0x231 + j, raw)
            if begin and end is None:
                if generation is None:
                    generation = raw[:16]
                if generation != raw[:16] or (commands[j] and (v["seq"] - commands[j][-1][2]) % 2**32 != 1):
                    raise ValueError("changed generation or missing command")
                commands[j].append((row["t"], v["steer_deg"], v["seq"]))
            sent[(j, raw[:16], v["seq"])] = v["steer_deg"]
            last_cmd[j] = v["steer_deg"]
        if row.get("id") in ("0x2b1", "0x2b2", "0x2b3"):
            j = int(row["id"][-1]) - 1
            raw = bytes.fromhex(row["data"])
            _, v = decode_rx(0x2B1 + j, raw)
            if v["validity"] != 31 or v["errors"]:
                if begin and end is None:
                    raise ValueError("invalid wheel state during motion")
                continue
            measured[j] = (row["t"], v["steer_deg"], v["wheel_rpm"])
            if begin:
                paired = sent.get((j, raw[:16], v["applied_seq"]))
                if paired is not None:
                    states[j].append((row["t"], v["steer_deg"], paired))
    if (
        None in (begin, settle, end, prior)
        or not begin < settle < end
        or any(len(c) != len(stamps) for c in commands)
    ):
        raise ValueError("incomplete trajectory")
    ticks = np.array(stamps)
    dt = np.diff(np.r_[prior, ticks])
    if dt.min() < 0.001 or dt.max() > 0.03:
        raise ValueError("host tick outside the 1–30 ms replay range")
    # Convert the wheel-aligned start to body angles. Keep calibration out of the export.
    origin = np.round(seed / 60.0) * 60.0
    if np.max(abs(seed - origin)) > 0.5:
        raise ValueError("expected wheels aligned before start")
    feedback = np.array(feedback)
    feedback[:, :3] -= origin
    feedback[:, 3:] *= WHEEL_SIGNS
    return SimpleNamespace(
        ticks=ticks,
        dt=dt,
        poses=poses,
        traces=traces,
        begin=begin,
        commands=np.array(commands),
        states=[np.array(a) for a in states],
        seed=seed - origin,
        feedback=feedback,
        origin=origin,
        settle=settle,
        end=end,
    )


def score(folder, bridges, export=None):
    plan = json.loads((folder / "plan.json").read_text())["trajectory"]
    data = samples(folder)
    path = plan_from_dict(plan)
    if not (
        (len(plan["waypoints"]) == 49 and abs(path.bounds()["max_radius_m"] - 3.19347) < 0.002)
        or (
            plan.get("route") == "figure_eight_tangents"
            and abs(path.bounds()["max_radius_m"] - 4.244) < 0.002
        )
    ):
        raise ValueError("expected the R0.8 rear figure eight")
    f = TrajectoryFollower(path, plan["follower"])
    f.start(data.poses[0])
    use = data.ticks < data.settle
    twist, feedforward, diff = [], [], []
    # Tick was stamped just after the follower. Compare the reconstruction with
    # logged velocities. Do not treat this as the exact pre-poll clock.
    for tick, pose, trace in zip(data.ticks, data.poses, data.traces, strict=True):
        if tick >= data.settle:
            break
        cmd = f.update(tick - data.ticks[0], pose)
        if trace:
            if any(trace[k] != f.last[k] for k in ("local_x_m", "local_y_m", "local_yaw_deg")):
                raise ValueError("pose does not match field input")
            diff.append([cmd[j] - trace[k] for j, k in enumerate(("vx_cmd", "vy_cmd", "omega_cmd"))])
        twist.append(cmd)
        feedforward.append([f.last[k] for k in ("vx_ff", "vy_ff", "omega_ff")])
    if len(diff) < 100:
        raise ValueError("too few logged commands")
    diff, twist = np.array(diff), np.array(twist)
    ticks = data.ticks[use] - data.begin
    grid = np.arange(0.5, data.settle - data.begin - 0.25, 0.02)
    rotation = 0.25 * np.c_[-np.sin(np.radians(MODULES)), np.cos(np.radians(MODULES))]
    vectors = twist[:, None, :2] + twist[:, None, 2:] * rotation
    ik = np.degrees(np.unwrap(np.arctan2(vectors[:, :, 1], vectors[:, :, 0]), axis=0))
    # The travel heading and equivalent steering angle can differ by 180 degrees.
    ik -= 180 * np.rint((ik[0] - data.seed) / 180)
    signals = {"ik": interp(grid, ticks, ik)}
    raw = {}
    for name, bridge in bridges.items():
        raw[name] = bridge.replay(data.seed, twist, data.feedback[use], data.dt[use])
        signals[name] = interp(grid, ticks, raw[name][:, :, 0])
    base_ff = bridges["standard"].replay(data.seed, feedforward, data.feedback[use], data.dt[use])
    signals["standard_ff_only"] = interp(grid, ticks, base_ff[:, :, 0])
    result = {
        "field_plan": sha(folder / "plan.json"),
        "inputs": len(ticks),
        "checked_commands": len(diff),
        "host_period_ms_p50_p99_max": np.percentile(1000 * data.dt[use], [50, 99, 100]),
        "velocity_reconstruction_rms_mm_s": 1000 * rms(np.linalg.norm(diff[:, :2], axis=1)),
        "omega_reconstruction_max_rad_s": np.max(abs(diff[:, 2])),
        "window_s": [grid[0], grid[-1]],
        "paired_field": [],
        "u2_reversal": {},
    }
    for j, table in enumerate(data.states):
        stamp, angle, cmd = table.T
        stamp = stamp - data.begin
        angle, cmd = angle - data.origin[j], cmd - data.origin[j]
        keep = (0.5 < stamp) & (stamp < data.settle - data.begin - 0.25)
        times = stamp[keep]
        if (
            len(times) < 300
            or np.max(np.diff(times)) > 0.060
            or times[0] > 0.56
            or times[-1] < grid[-1] - 0.06
        ):
            raise ValueError("state coverage too sparse")
        resampled = interp(np.arange(times[0], times[-1], 0.02), times, np.c_[cmd[keep], angle[keep]])
        fast = rms(highpass(resampled))
        result["paired_field"].append(
            {
                "unit": j + 1,
                "paired": len(times),
                "command_deg": fast[0],
                "actual_deg": fast[1],
                "abs_error_p95_deg": np.percentile(np.abs(angle_error(angle[keep], cmd[keep])), 95),
                "initial_max_error_deg": max(abs(angle_error(angle[stamp < 1], cmd[stamp < 1]))),
            }
        )
        if j == 1:
            result["u2_reversal"]["measured"] = reversal(stamp, angle)
        if j == 2:
            rest = (stamp >= data.end - data.begin) & (stamp <= data.end - data.begin + 1.0)
            result["u3_rest_overshoot_deg"] = max(0.0, np.max(angle[rest]))
    signals["recorded"] = np.stack(
        [
            interp(grid, c[:, 0] - data.begin, c[:, 1:2])[:, 0] - data.origin[j]
            for j, c in enumerate(data.commands)
        ],
        axis=1,
    )
    signals["actual"] = np.stack(
        [
            interp(grid, s[:, 0] - data.begin, s[:, 1:2])[:, 0] - data.origin[j]
            for j, s in enumerate(data.states)
        ],
        axis=1,
    )
    t, a, _ = data.commands[1].T
    result["u2_reversal"]["sent"] = reversal(t - data.begin, a)
    for name, v in raw.items():
        result["u2_reversal"][name] = reversal(ticks, v[:, 1, 0])
    result["highpass_rms_deg"] = {
        str(cut): {key: rms(highpass(s, cut)) for key, s in signals.items()} for cut in (2, 3, 4, 5)
    }
    result["angle_rms_vs_sent_deg"] = {k: rms(angle_error(signals[k], signals["recorded"])) for k in raw}
    result["ik_error_p95_deg"] = {
        k: np.percentile(np.abs(angle_error(signals[k], signals["ik"])), 95, axis=0) for k in raw
    }
    result["peak_wheel_rpm"] = {k: np.max(abs(v[:, :, 3]), axis=0) for k, v in raw.items()}
    result["peak_steer_dps"] = {k: np.max(abs(v[:, :, 1]), axis=0) for k, v in raw.items()}
    result["equivalence_max_abs"] = {
        k: np.max(abs(v - raw[other]), axis=(0, 1))
        for k, other in [("rebuilt", "standard"), ("previous", "substep")]
        if k in raw and other in raw
        for v in [raw[k]]
    }
    if export:
        names = [f"{key}_{j}" for key in signals for j in (1, 2, 3)]
        np.savetxt(
            export,
            np.column_stack([grid, *signals.values()]),
            delimiter=",",
            header=",".join(["t_s"] + names),
            comments="",
            fmt="%.6f",
        )
    return result


def serial(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    return value.item()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    for name in ("standard", "substep", "rebuilt", "previous"):
        parser.add_argument("--" + name, type=Path, required=name in ("standard", "substep"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trace-dir", type=Path)
    args = parser.parse_args()
    paths = {k: getattr(args, k) for k in ("standard", "substep", "rebuilt", "previous") if getattr(args, k)}
    libraries = {k: Bridge(p) for k, p in paths.items()}
    if args.trace_dir:
        args.trace_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "schema": "steering-figure-eight-1",
        "bridge_sha256": {k: sha(p) for k, p in paths.items()},
        "rpm_signs": WHEEL_SIGNS,
        "module_angles_deg": MODULES,
        "runs": [],
    }
    for i, folder in enumerate(args.folders, 1):
        export = args.trace_dir / f"steer-{i}.csv" if args.trace_dir else None
        summary["runs"].append(score(folder, libraries, export))
    args.output.write_text(json.dumps(summary, indent=2, allow_nan=False, default=serial) + "\n")


if __name__ == "__main__":
    main()
