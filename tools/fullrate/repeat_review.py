"""Score all six starts from one coherent full-rate capture, without device access."""

import json
import struct
import sys
from pathlib import Path

import numpy as np
from mcap.reader import make_reader

from tools.constants.robot_constants import DRIVE
from tools.fullrate.repeat_plan import COUNT
from tools.fullrate.steady_ab import Decoder, commands, reads, records


def motor_starts(a, refs, i, diagnostics, *, guard_marker=False):
    h = a[a[:, 2] == 0]
    goal = np.array([refs[n][i][3] for n in h[:, 1]]) * 0.001
    if not len(goal) or np.max(abs(goal)) > 30.01 or not np.all(np.diff(a[:, 0]) == 1):
        raise ValueError("invalid speed or timing")
    active = np.flatnonzero(abs(goal) > 0.05)
    groups = np.split(active, np.flatnonzero(np.diff(active) > 1) + 1)
    if len(groups) != 2 * COUNT or any(len(g) < 2 for g in groups):
        raise ValueError("expected six distinct legs")
    result = []
    for j, g in enumerate(groups):
        sign = int(np.sign(goal[g[0]]))
        if np.any(sign * goal[g] <= 0) or (j and sign == result[-1]["direction"]):
            raise ValueError("direction mismatch")
        at = int(h[g[0], 0])
        z = a[(a[:, 0] >= at) & (a[:, 0] < at + 200)]
        if len(z) != 200:
            raise ValueError("short departure window")
        demand = sign * (z[:, 7] - z[:, 8]) / 2
        before = [v[1] for v in diagnostics if at - 100 <= v[0] < at]
        after = [v for v in diagnostics if at <= v[0] < at + 250]
        if not before or not after:
            raise ValueError("missing drive diagnostics")
        result.append(
            {
                "round": j // 2 + 1,
                "leg": "back" if j % 2 else "out",
                "direction": sign,
                "drive_ms": at,
                "pre_i_raw": float(sign * np.mean(before)),
                "opposed_raw_s": float(np.maximum(0, -demand).sum() / 1000),
                "release_observed": False if guard_marker else any(v[2] for v in after),
                "guard_observed": any(v[2] for v in after) if guard_marker else None,
            }
        )
    return result


def review(folder):
    meta = json.loads((folder / "result.json").read_text())
    info = json.loads((folder / "fullrate.json").read_text())
    if not (
        meta["completed"]
        and meta["off"]
        and len(meta["rounds"]) == COUNT
        and meta["trial_rpm_limit"] == 30
        and meta["variant"] in ("A", "C")
        and not info["decoder_errors"]
        and len(info["units"]) == 3
        and all(u["continuous"] and not u["not_enqueued"] for u in info["units"])
    ):
        raise ValueError("interrupted or incomplete recording, retain for diagnosis")
    refs = commands(folder, None)
    dec = Decoder()
    diag = [[], [], []]
    for _, data in reads(next((folder / "bag").glob("*.mcap"))):
        for packet in dec.feed(data):
            for kind, d in records(packet):
                if kind != 0x92 or len(d) != 75 or not d[71] & 1:
                    continue
                i = struct.unpack_from("<H", d, 8)[0] - 0x5A1
                if 0 <= i < 3:
                    diag[i].append(
                        (
                            struct.unpack_from("<I", d, 11)[0],
                            struct.unpack_from("<h", d, 59)[0],
                            bool(d[72] & 128),
                        )
                    )
    if dec.drops:
        raise ValueError("decoder errors")
    motors = []
    for i, u in enumerate(info["units"]):
        raw = np.loadtxt(
            folder / f"motor_{i + 1}.csv", skiprows=1, delimiter=",", dtype=np.int64
        )
        if len(raw) != u["records"] or raw[0, 0] != u["first_ms"]:
            raise ValueError("mismatched CSV")
        motors.append(
            motor_starts(
                raw, refs, i, diag[i], guard_marker=meta["drive_tag"] == 0x88922300
            )
        )
    with next((folder / "bag").glob("*.mcap")).open("rb") as f:
        rows = [
            json.loads(m.data[8:].rstrip(b"\0"))
            for _, _, m in make_reader(f).iter_messages(topics=["/trial/sample"])
        ]
    legs = []
    for index in range(1, COUNT + 1):
        for phase in ("out", "back"):
            leg = [r for r in rows if r["round_index"] == index and r["phase"] == phase]
            if not leg or not all(
                r["run_id"] == folder.name
                and r["variant"] == meta["variant"]
                and r["drive_tag"] == meta["drive_tag"]
                and r["epoch"] == meta["epoch"]
                and r["boot"] == meta["boot"]
                for r in leg
            ):
                raise ValueError("inconsistent leg")
            yaw0 = next(r["odometry"][3] for r in rows if r["phase"] == "start")
            t = np.array([r["t"] for r in leg])
            if not np.all((np.diff(t) > 0) & (np.diff(t) < 0.1)):
                raise ValueError("sample gap")
            s = 1 if phase == "out" else -1
            cmd = s * np.array([r["vx"] for r in leg])
            pose = np.array([r["odometry"] for r in leg])
            yaw = pose[:, 3] - yaw0
            vx = s * (pose[:, 4] * np.cos(yaw) - pose[:, 5] * np.sin(yaw))
            times = []
            for v in [cmd, vx]:
                idx = np.flatnonzero(
                    v >= 0.5 * 30 * 2 * np.pi * DRIVE["wheel_radius_m"] / 60
                )
                times.append(t[idx[0]] if len(idx) else None)
            legs.append(
                {
                    "round": index,
                    "leg": phase,
                    "half_delay_ms": None
                    if None in times
                    else float(1000 * (times[1] - times[0])),
                    "stop": meta["rounds"][index - 1]["leg_stops"][phase],
                }
            )
    return {
        "trial": folder.name,
        "variant": meta["variant"],
        "tag": meta["drive_tag"],
        "legs": legs,
        "motors": motors,
    }


if __name__ == "__main__":
    print(json.dumps(review(Path(sys.argv[1])), indent=2, allow_nan=False))
