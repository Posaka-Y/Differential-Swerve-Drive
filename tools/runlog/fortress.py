"""Strict Dec 18 config-6 replay. All event times below are host-ready seconds."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import subprocess

from .analysis import bus_faults, host_reason, read

REVIEW = Path(__file__).resolve().parents[2] / "output/sim-review/odom-recal-20261218/imu-odom.json"
CONTROLS = "a1 a2 a3 c1 c2 c3 s2 s3 s4 g1_t420 g2_t420 g3_t420 g4_t420 h1r_t420".split()
# Detector, inclusive lead window (ms before manual_end), independent terminal evidence.
OK = "float profile completed"
BOUNDS = "grounded body left bounds"
SETTLE = "axis leg did not settle"
FAULTS = {
    "b1": ("PAIR", 12, 23, BOUNDS),
    "b2": ("PAIR", 3950, 3960, SETTLE),
    "b3": ("BODY_YAW_LIMIT", 0, 0, BOUNDS),
    "b4": ("PAIR", 10550, 10561, SETTLE),
    "s1": ("PAIR", 14515, 14526, OK),
    "h2_t420": ("U3_JOG_BUS", 3, 7, "Node permission lost"),
    "h2r_t420": ("J4", 301, 312, "trajectory follower: position error"),
}
R13 = "20261221-r13-field/rosbag2_2026_12_21-23_39_21"


@dataclass
class Trial:
    duration: float
    reason: str
    # Each segment restarts fusion across a gap. (host-ready, capture_us + seven SI values)
    segments: list
    ready: dict


def catalog():
    runs = json.loads(REVIEW.read_text())["runs"]
    if (set(runs) != set(CONTROLS) | set(FAULTS) or len(FAULTS) != 7 or len(CONTROLS) != 14
            or any(r["run"] != name or r["control"] != (name in CONTROLS)
                   for name, r in runs.items())):
        raise ValueError("incomplete or inconsistent Dec 18 catalog")
    return runs


def fixture(run):
    """Pin offline behavior with 50 Hz stimuli timed to the known events.

    Only replay of the real Dec 18 archive independently validates lead times.
    """
    name, end = run["run"], run["elapsed_s"]
    # Differential speed step. At 0.8 m/s the second interval passes 25 mm,
    # and the next same-sign observation confirms it. J4 uses a frozen counter.
    onset = {"b1": .852122, "b2": 15.563497, "b4": 15.682281, "s1": 1.169323,
             "h2r_t420": 12.077150}.get(name)
    t = onset % .020 if onset else .010
    segments = [[]]
    speed = .1 + .01 * (sum(name.encode()) % 40)
    while t <= end:
        if name == "h2_t420" and .060 < t < .080:
            segments.append([])
        else:
            j4, j5, j6, gz = 0., speed, speed, 0.
            if run["control"] and 1. <= t < 1.4:
                # Challenge the no-alarm windows with run-specific subthreshold
                # lateral and differential excursions from the archived review.
                j4 = max(run["max_two_mps"])
                j5 += run["pair_peak_two_mm"] / 200
            elif name == "h2r_t420":
                j4 = -.47 if t < onset - 1e-8 else 0.
            elif name == "b3":
                # Turning with mutually consistent encoders and gyro.
                gz = -.25
                j4, j5, j6 = .05, .02, -.02
            elif onset and onset - 1e-8 <= t < onset + .080 - 1e-8:
                j5 -= .8
            sample = (round(t * 1e6), j4, j5, j6, 0., 0., 0., gz)
            segments[-1].append((t, sample))
        t += .020
    ready = {i: [(0., {"status": 0x103})] for i in (1, 2, 3)}
    if name == "h2_t420":
        ready[3].append((2.914, {"status": 0x800}))
    return Trial(end, run["outcome"], segments, ready)


def recording(root, run):
    """Same capture alignment as replay_wp4_fusion, keeping all flags and receipt times."""
    path = root / ("2026-12-18_" + run["group"]) / run["run"] / "rc.jsonl"
    if not path.is_file():
        raise ValueError(f"missing archive entry {path}")
    import numpy as np
    from tools.constants.robot_constants import ODOMETRY
    from tools.localization import imu_wheel_check as check

    _, start, events, channels = read(path)
    finish, = [e for e in events if e["event"] == "manual_end"]
    end = finish["t"]
    ready = {i: [(t - start, v) for t, v in channels[f"u{i}_ready"] if t <= end]
             for i in (1, 2, 3)}
    pose, imu, counts, _ = check.load_signals(path)
    ref, _ = check.rest_reference(pose, imu, start)
    c = check.align(imu, counts, ref)
    m = np.column_stack([np.interp(c.time, imu.capture, x) for x in imu.values.T]) - ref
    scale = np.pi * ODOMETRY["wheel_diameter_m"] / ODOMETRY["counts_per_rev"]
    signs = [ODOMETRY[key]["count_sign"] for key in ("j4", "j5", "j6")]
    wheels = np.diff(counts.values, axis=0) * signs * scale / np.diff(counts.capture)[:, None]
    rows = np.column_stack((np.rint(c.time * 1e6), wheels, m[:, 3:], np.deg2rad(m[:, 2])))
    indices = np.flatnonzero((c.ready >= start) & (c.ready <= end) & c.valid)
    segments = [[(c.ready[i] - start, rows[i]) for i in part]
                for part in np.split(indices, np.flatnonzero(np.diff(indices) > 1) + 1)]
    return Trial(end - start, finish["reason"], segments, ready)


def fusion(binary, segment):
    if not segment:
        raise ValueError("missing fusion samples")
    data = "".join(("%.0f" + " %.10g" * 7 + "\n") % tuple(row) for _, row in segment)
    result = subprocess.run([binary], input=data, capture_output=True, check=True,
                            text=True, timeout=10)
    hits = {}
    restored = False
    for (time, _), line in zip(segment, result.stdout.splitlines(), strict=True):
        flags, bridge, raw_y, fused_y, lat, pair = map(float, line.split())
        if flags not in (0, 1, 2, 3) or not all(map(math.isfinite, (bridge, raw_y, fused_y, lat, pair))):
            raise ValueError(f"invalid fusion output at {time:.6f}")
        for bit, code in ((1, "J4"), (2, "PAIR")):
            if int(flags) & bit:
                hits.setdefault(code, time)
        if "J4" in hits and .18 <= time - hits["J4"] <= .22:
            # Lost negative lateral travel. The offline bridge must restore its sign.
            if int(bridge) & 0x8000 or fused_y >= raw_y - .03:
                raise ValueError("J4 bridge failed to restore negative Y travel")
            restored = True
    if "J4" in hits and not restored:
        raise ValueError("missing J4 bridge interval")
    return hits


def classify(binary, trial):
    hits = {}
    for segment in trial.segments:
        for code, time in fusion(binary, segment).items():
            hits.setdefault(code, time)
    for unit in (1, 2, 3):
        if not trial.ready.get(unit):
            raise ValueError(f"missing U{unit} READY evidence")
        for t, before, status in bus_faults(trial.ready[unit], 0):
            if (before, status) != (0x103, 0x800):
                raise ValueError(f"unexpected U{unit} transition {before} -> {status}")
            hits.setdefault(f"U{unit}_JOG_BUS", t)
    # b3 ended at the host bound. The polarity diagnosis itself is not a fusion alarm.
    if host_reason(trial.reason) == BOUNDS:
        yaw = float(trial.reason.split(" / ")[1].removesuffix(" deg"))
        if abs(yaw) > 10:
            hits["BODY_YAW_LIMIT"] = trial.duration
    return hits


def verify(binary, root=None):
    failures = []
    for name, run in catalog().items():
        try:
            trial = recording(root, run) if root is not None else fixture(run)
            if not abs(trial.duration - run["elapsed_s"]) <= .001:
                raise ValueError("unexpected run duration")
            if len(trial.segments) != 1 + (name == "h2_t420"):
                raise ValueError("unexpected number of sensor gaps")
            hits = classify(binary, trial)
            code, low, high, reason = FAULTS.get(name, (None, 0, 0, OK))
            expected = {code} if code else set()
            if set(hits) != expected or host_reason(trial.reason) != reason:
                raise ValueError(f"expected {expected} / {reason}, got {hits} / {trial.reason}")
            if code:
                lead = (trial.duration - hits[code]) * 1000
                if not low <= lead <= high:
                    raise ValueError(f"{code} lead {lead:.3f} ms outside [{low}, {high}]")
                print(f"  {name:10} {code:15} lead {lead:9.3f} ms")
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
            failures.append(f"{name}: {exc}")
    if failures:
        raise ValueError("\n".join(failures))
    print("  7/7 classified, 0/14 false positives")
