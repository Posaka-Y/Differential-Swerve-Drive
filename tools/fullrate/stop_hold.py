"""Compare late rotor motion to other holds on the same drive, offline only."""

import json
import sys
from pathlib import Path

import numpy as np

from tools.fullrate.hold_review import commands, diagnostics
from tools.fullrate.rpm_spikes import TRIALS


def comparison_window(b, tr):
    """Equal duration for all ID1 stops in the last attempt."""
    if len(b) < 1850:
        return None
    z = b[600:1850]
    tr = tr[(tr[:, 0] >= z[0, 0]) & (tr[:, 0] <= z[-1, 0])]
    return {
        "mean_demand": z[:, 7:9].mean(0).tolist(),
        "mean_reply": [float(z[z[:, 5 + j] == 1, 9 + j].mean()) for j in range(2)],
        "mean_i": tr[:, [4, 7]].mean(0).tolist(),
        "jumps": int(sum(abs(np.diff((z[:, 7] + z[:, 8]) * 0.5)) > 300)),
    }


def late_runs(b):
    # Diagnostic observation only. Three consecutive fresh rows avoid the
    # isolated RPM spikes. Count contiguous rows, not all physical motion.
    v = (b[:, 11] - b[:, 12]) * 32 / 11 / 38
    over = np.abs(v) >= 3
    active = np.flatnonzero(over & (b[:, 5] == 1) & (b[:, 6] == 1))
    for h in np.split(active, np.flatnonzero(np.diff(active) > 1) + 1):
        if len(h) < 3 or h[0] < 600 or over[h[0] - 200 : h[0]].any():
            continue
        yield h


def holds(a, refs, i):
    heads = a[a[:, 2] == 0]
    mask = np.array([not any(refs[k][i][1:]) for k in heads[:, 1]])
    idx = np.flatnonzero(mask & (np.cumsum(~mask) > 0))
    count = 0
    for group in np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1):
        if len(group) < 2 or group[0] == 0:
            continue
        lo, hi = heads[group[[0, -1]], 0]
        if hi - lo < 800:
            continue
        first, last = heads[group[[0, -1]], 1]
        if any(refs[n][i] != refs[first][i] for n in range(first, last + 1)):
            raise ValueError("command within hold changed")
        count += 1
        yield count, a[(a[:, 0] >= lo) & (a[:, 0] < hi)]


def analyze(folder):
    meta = json.loads((folder / "fullrate.json").read_text())
    if (
        len(meta["units"]) != 3
        or meta["decoder_errors"]
        or not all(u["continuous"] and not u["not_enqueued"] for u in meta["units"])
    ):
        raise ValueError("invalid stream")
    refs = commands(folder, None)
    out = []
    for i, tr in enumerate(diagnostics(folder)):
        a = np.loadtxt(
            folder / f"motor_{i + 1}.csv", delimiter=",", skiprows=1, dtype=np.int64
        )
        if (
            tr[0, 0] < a[0, 0]
            or tr[-1, 0] > a[-1, 0]
            or len(a) != meta["units"][i]["records"]
        ):
            raise ValueError("invalid local times or record count")
        if not np.all(np.diff(a[:, 0]) == 1) or not np.array_equal(
            a[tr[:, 0] - a[0, 0], 7:9], tr[:, 1:3]
        ):
            raise ValueError("diagnostic alignment")
        for n, b in holds(a, refs, i):
            s = (b[:, 7] + b[:, 8]) / 2
            t0 = b[0, 0]
            events = []
            for h in late_runs(b):
                k = h[0]
                ms = int(b[k, 0])
                r = tr[(tr[:, 0] >= ms - 200) & (tr[:, 0] <= ms - 30)]
                if not len(r) or np.any(r[:, 9] != 7):
                    raise ValueError("diagnostic window invalid")
                ff = (r[:, 1] + r[:, 2]) / 2 - r[:, 3:6].sum(axis=1)
                jumps = np.flatnonzero(abs(np.diff(s)) > 300) + 1
                delta = np.unwrap(
                    b[k - 30 : h[-1] + 1, 13:15].astype(float), period=8192, axis=0
                )
                events.append(
                    {
                        "ms": ms,
                        "after_zero_ms": int(k),
                        "fresh_streak_ms": len(h),
                        "pre_jumps": int(sum((jumps >= k - 500) & (jumps < k))),
                        "first_later_jump_ms": int(jumps[jumps >= k][0] - k)
                        if (jumps >= k).any()
                        else None,
                        "mean_ff": float(ff.mean()),
                        "mean_sp": float(r[:, 3].mean()),
                        "mean_si": float(r[:, 4].mean()),
                        "mean_di": float(r[:, 7].mean()),
                        "mean_motor_cmd": r[:, 1:3].mean(0).tolist(),
                        "angle_change_deg": (
                            (delta[-1] - delta[0]) * 360 / 8192
                        ).tolist(),
                        "peak_rpm": float(max(abs(b[h, 11] - b[h, 12])) * 32 / 11 / 38),
                    }
                )
            t = tr[(tr[:, 0] >= t0 + 600) & (tr[:, 0] <= b[-1, 0])]
            window = b[600:, 7:9]
            averages = np.lib.stride_tricks.sliding_window_view(
                window, 170, axis=0
            ).mean(2)
            out.append(
                {
                    "trial": folder.name,
                    "unit": i + 1,
                    "hold": n,
                    "start_ms": int(t0),
                    "duration_ms": len(b),
                    "comparison": comparison_window(b, tr),
                    "events": events,
                    "peak_170ms_abs_mean": np.max(abs(averages), axis=0).tolist(),
                    "median_abs_di": float(np.median(abs(t[:, 7]))),
                    "jumps": int(sum(abs(np.diff(s[600:])) > 300)),
                }
            )
    return out


if __name__ == "__main__":
    trials = TRIALS + ("075512-2f4c38d4",)
    result = [
        x
        for trial in trials
        for x in analyze(Path(sys.argv[1]) / ("cross-cycle-20261220-" + trial))
    ]
    print(json.dumps(result, indent=2, allow_nan=False))
