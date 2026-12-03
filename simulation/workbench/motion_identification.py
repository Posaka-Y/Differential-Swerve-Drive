"""Fit a wheel response on two runs and check it on the untouched third run."""
from bisect import bisect_right
import gzip
import json
import math
from pathlib import Path
import statistics

from motion_review import _observations
from motion_trace import _wheel_frame


def _records(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row


def wheel_samples(path):
    commands, states = ({i: [] for i in (1, 2, 3)} for _ in range(2))
    start = end = None
    for row in _records(path):
        t = row.get("t")
        if type(t) not in (float, int) or not math.isfinite(t):
            continue
        event = row.get("event")
        if event in ("straight_motion_requested", "float_profile_start") and start is None:
            start = t
        if event in ("straight_end", "float_profile_done"):
            end = t
        if not ("data" in row and ("id" in row or "tx_id" in row)):
            continue
        try:
            frame = _wheel_frame(row)
        except (KeyError, TypeError, ValueError):
            continue
        if frame is not None:
            wheel, transmit, generation, rpm = frame
            if rpm is not None and math.isfinite(rpm):
                (commands if transmit else states)[wheel].append((t, generation[:2], rpm))
    if start is None or end is None or end <= start:
        return {}
    samples = {}
    for wheel, command in commands.items():
        command = sorted((t, gen, rpm) for t, gen, rpm in command if start - .2 <= t <= end)
        timestamps = [x[0] for x in command]
        pairs = []
        for t, gen, actual in sorted(states[wheel]):
            if not start <= t <= end:
                continue
            i = bisect_right(timestamps, t) - 1
            if i >= 0:
                at, cmd_gen, target = command[i]
                if cmd_gen == gen and t - at <= .08:
                    pairs.append((t, target, actual))
        if len(pairs) >= 50 and max(abs(x[1]) for x in pairs) >= 5:
            samples[wheel] = pairs
    return samples


def response(samples, tau_s):
    estimate, previous = 0.0, None
    for t, target, actual in samples:
        if previous is None or t - previous > .12:
            estimate = target
        elif tau_s == 0:
            estimate = target
        else:
            estimate += -math.expm1(-(t - previous) / tau_s) * (target - estimate)
        previous = t
        yield estimate, actual


def identify(training, validation):
    if len(training) != 2 or not all(training) or not validation:
        return None
    tested = []
    for tau_ms in (0, *range(10, 201, 10), 250, 300):
        tau_s = tau_ms / 1000
        points = [p for run in training for p in response(run, tau_s)]
        energy = sum(pred ** 2 for pred, _ in points)
        if not energy:
            continue
        gain = sum(pred * obs for pred, obs in points) / energy
        if not 0 < gain <= 2:
            continue
        train_rmse = math.sqrt(statistics.mean((gain * pred - obs) ** 2 for pred, obs in points))
        tested.append((train_rmse, tau_ms, gain))
    if not tested:
        return None
    train_rmse, tau_ms, gain = min(tested)
    predictions = list(response(validation, tau_ms / 1000))
    fit_error = math.sqrt(statistics.mean((gain * pred - obs) ** 2 for pred, obs in predictions))
    baseline = math.sqrt(statistics.mean((target - obs) ** 2 for _, target, obs in validation))
    return dict(gain=round(gain, 4), response_ms=tau_ms, training_rmse_rpm=round(train_rmse, 2),
                baseline_rpm=round(baseline, 2), validation_rpm=round(fit_error, 2), improved=fit_error < baseline)


def _lateral(directory):
    path = directory / "evaluation.json"
    if not path.is_file():
        return {}
    legs = json.loads(path.read_text())["trials"][0]["legs"]
    result = {}
    for leg in ("out", "back"):
        data = legs[leg]["sources"]["f405"]
        for endpoint in ("endpoint", "settled_endpoint") if leg == "out" else ("settled_endpoint",):
            value = (data.get(endpoint) or {}).get("lateral_mm")
            if type(value) in (float, int) and math.isfinite(value):
                result[f"{leg}_{endpoint}"] = value
    if "out_endpoint" in result and "out_settled_endpoint" in result:
        result["turn_change"] = result["out_settled_endpoint"] - result["out_endpoint"]
    if "back_settled_endpoint" in result and "out_settled_endpoint" in result:
        result["return_change"] = result["back_settled_endpoint"] - result["out_settled_endpoint"]
    return result


def trajectory(path):
    """Project the F405 path into the start-body frame, preserving log gaps."""
    poses, stamps, _, _ = _observations(_records(path))
    start = stamps.get("auto_origin", stamps.get("float_profile_start"))
    end = stamps.get("straight_end", stamps.get("float_profile_done"))
    if start is None or end is None or end <= start:
        return []
    ordered = sorted((t, generation, pose) for t, generation, pose in poses if start - .1 <= t <= end)
    origin = min((row for row in ordered if row[2] is not None),
                 key=lambda row: abs(row[0] - start), default=None)
    if origin is None or abs(origin[0] - start) > .1:
        return []
    _, generation, (x0, y0, yaw0) = origin
    if any(row[1] != generation for row in ordered):
        return []
    angle = math.radians(yaw0)
    c, s = math.cos(angle), math.sin(angle)
    segments = [[]]
    for t, _, pose in ordered:
        if t < start:
            continue
        current = segments[-1]
        if pose is None or (current and t - start - current[-1][0] > .12):
            if current:
                segments.append([])
            current = segments[-1]
        if pose is None:
            continue
        x, y, yaw = pose
        dx, dy = x - x0, y - y0
        current.append([t - start, c * dx + s * dy, -s * dx + c * dy, math.remainder(yaw - yaw0, 360)])
    valid = [segment for segment in segments if len(segment) >= 2]
    stride = max(1, math.ceil(sum(map(len, valid)) / 280))
    return [[[round(value, 3) for value in segment[i]]
             for i in sorted(set(range(0, len(segment), stride)) | {len(segment) - 1})]
            for segment in valid]


def analyze(job_root, completed):
    """Keep unavailable channels explicit and never pool partial identification runs."""
    per_run = []
    trajectories = []
    for job in completed:
        directory = job_root / job["id"]
        drive = next((directory / name for name in ("roundtrip.jsonl", "straight-drive.jsonl", "manual.jsonl",
                                                      "roundtrip.jsonl.gz", "straight-drive.jsonl.gz", "manual.jsonl.gz")
                      if (directory / name).is_file()), None)
        try:
            lateral = _lateral(directory)
        except (ValueError, OSError, KeyError, IndexError, TypeError):
            lateral = {}
        per_run.append((lateral, wheel_samples(drive) if drive else {}))
        if drive:
            path = trajectory(drive)
            if path:
                trajectories.append({"attempt": job.get("attempt"), "segments": path})
    axes = {}
    for key in ("out_endpoint", "out_settled_endpoint", "turn_change", "return_change", "back_settled_endpoint"):
        values = [lateral[key] for lateral, _ in per_run if key in lateral]
        if values:
            axes[key] = dict(mean_mm=round(statistics.mean(values), 2), n=len(values))
    wheels = {}
    inspections = [j.get("inspection", {}) for j in completed]
    identities = [entry.get("identity") for entry in inspections]
    compatible = len(identities) == 3 and all(identities) and all(identity == identities[0] for identity in identities)
    usable = compatible and all(entry.get("valid_for_repeats", True) for entry in inspections)
    if usable:
        # The order is established by run sequence before looking at fit scores.
        for wheel in (1, 2, 3):
            traces = [data.get(wheel, ()) for _, data in per_run]
            info = identify(traces[:2], traces[2])
            if info:
                wheels[str(wheel)] = info
    return dict(lateral=axes, wheels=wheels, same_condition=bool(usable), trajectories=trajectories)
