"""Observed session endpoints, repeat dispersion and empirical endpoint perturbations."""
import base64
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
from random import Random
from statistics import mean, stdev


METRICS = ("final_x_mm", "final_y_mm", "final_yaw_deg")
OUTCOMES = ("completed", "stopped", "failed", "unknown")
DRIVE_SHARE = tuple(f"u{unit}_drive_share" for unit in (1, 2, 3))
STATE_GAP = tuple(f"u{unit}_state_gap_std_ms" for unit in (1, 2, 3))
OBSERVATION_FAMILIES = {
    "drive_share": DRIVE_SHARE,
    "state_gap_std_ms": STATE_GAP,
    "lateral_drift_mm": ("lateral_drift_mm",),
    "joint": DRIVE_SHARE + STATE_GAP + ("lateral_drift_mm",),
}
OBSERVATION_METHOD = (
    "Absolute commanded drive-current fractions on matched DIAG snapshots, STATE receive-interval standard "
    "deviations in milliseconds during translation, and F405 lateral drift in millimetres to the left of travel. "
    "These quantities describe measured repeat variability in the indicated units. "
    "Inferring simulation parameters requires a separate calibration."
)
POSE_MAX_AGE_S = 0.10
GENERATION = ("boot", "frame_epoch", "config_revision")


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _key(value):
    return sha256(_json(value).encode()).hexdigest()


def site_id(config):
    site = config.get("site_id")
    if not site and config.get("repo"):
        site = "site-" + _key([config.get("host"), config["repo"]])[:12]
    return site


def _records(path):
    if path is None:
        return
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row


def _choose(directory, *names):
    return next((directory / name for name in names if (directory / name).is_file()), None)


def _read_dict(directory, name):
    path = _choose(directory, name)
    if path:
        try:
            data = json.loads(path.read_text())
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass
    return {}


def _vector(value):
    return isinstance(value, (list, tuple)) and len(value) == 3 and all(_number(n) for n in value)


def _lidar_scan(row):
    if not _number(row.get("t")):
        return False
    ranges = row.get("ranges_mm")
    if isinstance(ranges, str):
        try:
            raw = base64.b64decode(ranges, validate=True)
        except ValueError:
            return False
        return len(raw) >= 2 and len(raw) % 2 == 0 and any(
            pair not in (b"\x00\x00", b"\xff\xff")
            for pair in (raw[i:i+2] for i in range(0, len(raw), 2))
        )
    walls = row.get("walls")
    return isinstance(walls, dict) and any(
        isinstance(wall, dict) and _number(wall.get("d_m")) and wall["d_m"] > 0
        for wall in walls.values()
    )


def _observations(records):
    poses, stamps, auto_plan = [], {}, {}
    counts = dict(lidar_scans=0, odom_counts=0, imu=0)
    seen = set()
    for row in records:
        event = row.get("event")
        if isinstance(event, str) and _number(row.get("t")):
            if event in ("float_profile_start", "float_profile_done", "manual_end", "auto_origin", "straight_end"):
                stamps[event] = row["t"]
            if event == "auto_plan":
                auto_plan = row
        record = row.get("odom_rec")
        if not isinstance(record, dict):
            continue
        t = record.get("received_monotonic_s", record.get("host_s", row.get("t")))
        generation = tuple(record.get(field) for field in GENERATION)
        ident, value = record.get("id"), record.get("value")
        if not _number(t) or not isinstance(value, dict) or not all(type(v) is int for v in generation):
            continue
        if ident not in ("0x304", "0x344", "0x314"):
            continue
        sequence = record.get("sequence")
        key = (ident, generation, sequence if type(sequence) is int else t)
        if key in seen:
            continue
        seen.add(key)
        mask = value.get("validity")
        if ident == "0x304":
            xyh = tuple(value.get(k) for k in ("x_mm", "y_mm", "yaw_deg"))
            valid = type(mask) is int and mask & 7 == 7 and _vector(xyh)
            poses.append((t, generation, xyh if valid else None))
        elif ident == "0x344":
            raw = value.get("counts")
            if isinstance(raw, list) and len(raw) == 3 and all(type(n) is int for n in raw):
                counts["odom_counts"] += 1
        elif type(mask) is int and mask & 0x3f == 0x3f and _vector(value.get("gyro_degps")) and _vector(value.get("accel_mps2")):
            counts["imu"] += 1
    return poses, stamps, counts, auto_plan


def _timed_endpoint(poses, start, end):
    if start is None or end is None or end <= start:
        raise ValueError("Timed profile start and end were not observed")
    valid = [pose for pose in poses if pose[2] is not None]
    begin = min(valid, key=lambda pose: abs(pose[0] - start), default=None)
    finish = min(valid, key=lambda pose: abs(pose[0] - end), default=None)
    if (begin is None or finish is None
            or abs(begin[0] - start) > POSE_MAX_AGE_S or abs(finish[0] - end) > POSE_MAX_AGE_S
            or finish[0] <= begin[0]):
        raise ValueError("Valid F405 pose samples within 100 ms of both profile endpoints were not observed")
    if any(generation != begin[1] for t, generation, _ in poses
           if min(begin[0], start) <= t <= max(finish[0], end)):
        raise ValueError("F405 odometry generation changed during the timed profile")
    x0, y0, yaw0 = begin[2]
    x, y, yaw = finish[2]
    heading = math.radians(yaw0)
    dx, dy = x - x0, y - y0
    return dict(zip(METRICS, (dx * math.cos(heading) + dy * math.sin(heading),
                              -dx * math.sin(heading) + dy * math.cos(heading),
                              math.remainder(yaw - yaw0, 360))))


def inspect_run(directory, result, request):
    """Read existing immutable logs and describe measurements and their provenance."""
    directory = Path(directory)
    distance = request.get("mode") == "distance"
    drive_names = ("roundtrip.jsonl", "straight-drive.jsonl") if distance else ("manual.jsonl",)
    lidar_names = ("lidar.jsonl", "straight-lidar.jsonl", "lidar_raw.jsonl", "converted/lidar_raw.jsonl")
    drive = _choose(directory, *(path for name in drive_names for path in (name, name + ".gz")))
    lidar = _choose(directory, *(path for name in lidar_names for path in (name, name + ".gz")))
    issues = []
    try:
        poses, stamps, sensors, auto_plan = _observations(_records(drive))
    except (OSError, EOFError) as error:
        poses, stamps, sensors, auto_plan = _observations(())
        issues.append(f"Drive log could not be read: {error}")
    try:
        sensors["lidar_scans"] = sum(_lidar_scan(row) for row in _records(lidar))
    except (OSError, EOFError) as error:
        issues.append(f"LiDAR log could not be read: {error}")
    for key in sensors:
        if not sensors[key]:
            issues.append(f"No observed valid {key} samples")

    config = _read_dict(directory, "run_config.json")
    plan = _read_dict(directory, "plan.json")
    reported = result.get("provenance") or {}
    configured = {**request, **config}
    drive_tag = auto_plan.get("drive_tag") or config.get("drive_tag") or result.get("drive_tag") or request.get("drive_tag")
    endpoint_start = stamps.get("auto_origin" if distance else "float_profile_start")
    end_event = "straight_end" if distance else "float_profile_done"
    endpoint_end = stamps.get(end_event, stamps.get("manual_end") if not distance else None)
    generations = {generation for t, generation, _ in poses
                   if endpoint_start is not None and endpoint_end is not None
                   and endpoint_start - POSE_MAX_AGE_S <= t <= endpoint_end + POSE_MAX_AGE_S}
    generation = next(iter(generations)) if len(generations) == 1 else None
    identity = {k: request.get(k) for k in ("mode", "motion", "direction", "rpm", "seconds", "distance_m")}
    identity.update(
        site_id=site_id(configured), test_stage=configured.get("test_stage"), body=config.get("configuration") or request.get("body"),
        contact=config.get("contact", "grounded"), drive_tag=drive_tag,
        odom_tag=configured.get("odom_tag"), odom_config_revision=generation[2] if generation else None,
        drive_origin=configured.get("drive_origin"), drive_polarity=configured.get("drive_polarity"),
        alignment_hash=(reported.get("sha256") or {}).get(".local/firmware/config/canable-rc-alignment.json") or configured.get("alignment_hash"),
        control=auto_plan.get("control_sha256") or (reported.get("sha256") or None),
        plan_sha256=_key(plan) if plan else None,
        wheel_cap_rpm=result.get("wheel_cap_rpm", auto_plan.get("wheel_cap_rpm", config.get("wheel_cap_rpm"))),
        wall_m=request.get("wall_m") if distance else None,
        normal_deg=request.get("normal_deg") if distance else None,
        launcher_sha256=request.get("launcher_sha256") if distance else None,
        executed_distance_m=result.get("executed_distance_m") if distance else None,
        measurement="F405 settled round-trip return" if distance else "F405 timed profile endpoints",
    )
    for field in ("site_id", "drive_tag", "drive_origin", "drive_polarity", "control"):
        if identity[field] is None:
            issues.append(f"Unrecorded condition identity: {field}")
    metrics = {}
    valid_for_repeats = config.get("valid_for_identification", True) is not False
    if not valid_for_repeats:
        issues.append(config.get("reason") or "Run configuration excludes this run from identification")
    if distance:
        observed = result.get("metrics") or {}
        metrics = {name: observed[name] for name in METRICS if _number(observed.get(name))}
        if not metrics:
            issues.append("No measured F405 settled return endpoint")
    else:
        try:
            metrics = _timed_endpoint(poses, endpoint_start, endpoint_end)
        except ValueError as error:
            issues.append(str(error))
    return dict(metrics=metrics, sensors=sensors, identity=identity, issues=issues,
                valid_for_repeats=valid_for_repeats, odom_generation=generation)


def _stats(values):
    return dict(n=len(values), mean=mean(values) if values else None,
                sample_sd=stdev(values) if len(values) > 1 else None,
                min=min(values, default=None), max=max(values, default=None))


def _spread(values, yaw=False):
    if yaw and values:
        reference = min(values)
        values = [reference + math.remainder(value - reference, 360) for value in values]
    return _stats(values)


def _groups(jobs):
    groups = {}
    for job in jobs:
        if job.get("phase") == "running":
            continue
        result = job.get("result") or {}
        inspection = job.get("inspection") or result.get("inspection") or {}
        identity = inspection.get("identity") or job.get("request", {}).copy()
        identity = {key: value for key, value in identity.items() if key != "prediction"}
        allow_pooling = all(identity.get(name) is not None for name in ("site_id", "drive_tag", "plan_sha256"))
        if job.get("archived") and identity.get("archive_cohort"):
            # Historical runs can share a documented capture cohort without a controller hash.
            allow_pooling = allow_pooling and all(identity.get(name) is not None for name in
                                                  ("alignment_hash", "drive_polarity", "odom_config_revision"))
        else:
            allow_pooling = allow_pooling and identity.get("control") is not None
        if identity.get("mode") == "distance":
            allow_pooling = allow_pooling and _number(identity.get("executed_distance_m"))
        group_id = _key(identity if allow_pooling else [identity, job["id"]])[:24]
        group = groups.setdefault(group_id, dict(id=group_id, identity=identity, counts=Counter(),
                                                  run_ids=[], issues=set(), repeats=[], observations=[],
                                                  residuals=defaultdict(list)))
        fallback = "failed" if job.get("phase") == "error" else "unknown"
        raw_outcome = result.get("outcome", fallback)
        outcome = raw_outcome if raw_outcome in OUTCOMES else "unknown"
        group["counts"][outcome] += 1
        group["run_ids"].append(job["id"])
        group["issues"].update(inspection.get("issues", ()))
        measured = inspection.get("metrics") or {}
        if outcome != "completed" or not inspection.get("valid_for_repeats", True):
            continue
        trace = job.get("trace") or result.get("trace") or {}
        observed = trace.get("randomization_observations") or {}
        observations = {name: observed[name] for name in OBSERVATION_FAMILIES["joint"]
                        if _number(observed.get(name))}
        if observations:
            group["observations"].append(observations)
        if measured:
            group["repeats"].append({name: measured[name] for name in METRICS if _number(measured.get(name))})
        prediction = job.get("request", {}).get("prediction") or {}
        source = prediction.get("source")
        if not source:
            continue
        residual = {}
        for name in METRICS:
            expected, actual = (prediction.get("metrics") or {}).get(name), measured.get(name)
            if _number(expected) and _number(actual):
                error = actual - expected
                residual[name] = math.remainder(error, 360) if name == "final_yaw_deg" else error
        if residual:
            group["residuals"][source].append(residual)
    return groups


def _aggregate(rows, *, unwrap_yaw=True):
    return {key: _spread([row[key] for row in rows if key in row], yaw=unwrap_yaw and key == "final_yaw_deg")
            for key in METRICS}


def _complete_vectors(rows, keys):
    return [row for row in rows if all(key in row for key in keys)]


def _observation_vectors(group):
    return {family: _complete_vectors(group["observations"], keys)
            for family, keys in OBSERVATION_FAMILIES.items()}


def review(jobs):
    """Summarize compatible completed repeats and prediction residuals (observed minus predicted)."""
    groups = []
    for group in _groups(jobs).values():
        observation_stats = {}
        for key in OBSERVATION_FAMILIES["joint"]:
            values = [row[key] for row in group["observations"] if key in row]
            if values:
                observation_stats[key] = _stats(values)
        groups.append(dict(id=group["id"], identity=group["identity"], run_ids=group["run_ids"],
                           counts={key: group["counts"][key] for key in OUTCOMES}, issues=sorted(group["issues"]),
                           metrics=_aggregate(group["repeats"]),
                           noise_sample_n=len(_complete_vectors(group["repeats"], METRICS)),
                           observations=observation_stats,
                           observation_sample_n={family: len(rows)
                                                 for family, rows in _observation_vectors(group).items()},
                           residuals={source: _aggregate(rows, unwrap_yaw=False)
                                      for source, rows in group["residuals"].items()}))
    return dict(groups=groups, frame_method="F405 start-body +X forward, +Y left, +yaw counterclockwise",
                residual_method="observed minus predicted, shortest signed yaw difference",
                observation_method=OBSERVATION_METHOD)


def sample_endpoint_noise(jobs, group_id, seed, count):
    """Resample complete centered repeat vectors, preserving empirical cross-axis correlations."""
    if type(seed) is not int or not 0 <= seed <= 2**53 - 1:
        raise ValueError("Seed must be a non-negative safe integer")
    if type(count) is not int or not 1 <= count <= 10000:
        raise ValueError("Sample count must be from 1 to 10000")
    group = _groups(jobs).get(group_id)
    if group is None:
        raise ValueError("Unknown repeat group")
    complete = _complete_vectors(group["repeats"], METRICS)
    observed = _observation_vectors(group)
    if len(complete) < 2 and all(len(rows) < 2 for rows in observed.values()):
        raise ValueError("At least two compatible completed repeats with a common measurement are required")
    samples = []
    if len(complete) >= 2:
        stats = _aggregate(complete)
        centers = {key: stats[key]["mean"] for key in METRICS}
        samples = _sample_centered(complete, METRICS, centers, Random(seed), count)
    observation_samples = {}
    for family, rows in observed.items():
        if len(rows) < 2:
            continue
        keys = OBSERVATION_FAMILIES[family]
        centers = {key: mean(row[key] for row in rows) for key in keys}
        # Each family has an independent stream; absent families preserve other results.
        rng = Random(f"{seed}:{family}")
        observation_samples[family] = dict(
            source_n=len(rows), centers=centers,
            samples=_sample_centered(rows, keys, centers, rng, count),
        )
    return dict(group_id=group_id, seed=seed, source_n=len(complete), samples=samples,
                method="Empirical centered F405 endpoint perturbations, sampled as correlated repeat vectors",
                observation_samples=observation_samples, observation_method=OBSERVATION_METHOD)


def _sample_centered(rows, keys, centers, rng, count):
    centered = []
    for row in rows:
        vector = {key: row[key] - centers[key] for key in keys}
        if "final_yaw_deg" in vector:
            vector["final_yaw_deg"] = math.remainder(vector["final_yaw_deg"], 360)
        centered.append(vector)
    # A seeded export stays stable even when the input job list is reversed.
    centered.sort(key=lambda vector: tuple(vector[key] for key in keys))
    return rng.choices(centered, k=count)
