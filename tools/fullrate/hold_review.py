"""Join millisecond motor logs to sparse controller diagnostics. Offline only."""

import json
import struct
import sys
from pathlib import Path

import numpy as np
from mcap.reader import make_reader

from tools.fullrate.four_speeds import TRIALS
from tools.fullrate.motion_review import review as motion_review
from tools.fullrate.steady_ab import Decoder, commands, reads, records

EXTRA = ("065940-fc68eecf", "070136-00ac4c96", "070302-dbd93447")


def diagnostics(folder):
    decoder = Decoder()
    trace = [[] for _ in range(3)]
    for _, data in reads(next((folder / "bag").glob("*.mcap"))):
        for packet in decoder.feed(data):
            for kind, d in records(packet):
                if kind != 0x92 or len(d) != 75:
                    continue
                i = struct.unpack_from("<H", d, 8)[0] - 0x5A1
                if 0 <= i < 3 and d[71] & 1:
                    trace[i].append(
                        (
                            struct.unpack_from("<I", d, 11)[0],
                            *struct.unpack_from("<2h", d, 27),
                            *struct.unpack_from("<6h", d, 51),
                            d[71],
                        )
                    )
    if decoder.drops or not all(trace):
        raise ValueError("missing diagnostics")
    return [np.array(x, dtype=np.int64) for x in trace]


def inspect(a, tr, refs, i):
    if not np.all(np.diff(a[:, 0]) == 1) or not np.all(a[:, 4]):
        raise ValueError("discontinuous motor log")
    if tr[0, 0] < a[0, 0] or tr[-1, 0] > a[-1, 0]:
        raise ValueError("diagnostic outside timeline")
    if not np.array_equal(a[tr[:, 0] - a[0, 0], 7:9], tr[:, 1:3]):
        raise ValueError("diagnostic timing mismatch")
    heads = a[a[:, 2] == 0]
    ref = np.array([refs[n][i][3] / 1000 for n in heads[:, 1]])
    sign = int(np.sign(ref[np.flatnonzero(abs(ref) > 0.05)[-1]]))
    b = heads[np.flatnonzero(sign * ref > 0.05)[0], 0]
    if not np.any(ref[heads[:, 0] < b] * sign < -0.05):
        raise ValueError("no outbound motion")
    before = tr[(tr[:, 0] >= b - 100) & (tr[:, 0] < b)]
    y = a[(a[:, 0] >= b) & (a[:, 0] < b + 2000)]
    if len(before) < 3 or len(y) != 2000:
        raise ValueError("incomplete reversal")
    current = (y[:, 7] - y[:, 8]) * sign / 2
    f = y[50:100]
    f = f[(f[:, 5] == 1) & (f[:, 6] == 1)]
    if not len(f):
        raise ValueError("no new replies")
    tail = a[-2000:]
    steer = (tail[:, 7] + tail[:, 8]) / 2
    drive = (tail[:, 7] - tail[:, 8]) / 2
    t = tr[tr[:, 0] >= tail[0, 0]]
    # With no shared scaling, residual includes the friction term and rounding.
    residual = (t[:, 1] + t[:, 2]) / 2 - t[:, 3:6].sum(axis=1)
    jumps = abs(np.diff(steer))
    return {
        "median_jump_over300": float(np.median(jumps[jumps > 300]))
        if (jumps > 300).any()
        else None,
        "residual_min": float(residual.min()),
        "residual_max": float(residual.max()),
        "start_ms": int(b),
        "back_sign": sign,
        "pre_i": float(sign * before[:, 7].mean()),
        "mean_cmd_50_99": float(current[50:100].mean()),
        "mean_feedback_50_99": float(((f[:, 9] - f[:, 10]) * sign / 2).mean()),
        "first_positive_window_ms": int(
            np.flatnonzero(np.convolve(current, np.ones(20) / 20, "valid") > 0)[0]
        ),
        "negative_cmd_area_200ms": float(np.maximum(0, -current[:200]).sum() / 1000),
        "peak_motor": int(abs(y[:, 7:9]).max()),
        "saturation_samples": int(np.count_nonzero(tr[:, 9] & 32)),
        "tail_jumps": int((abs(np.diff(steer)) > 300).sum()),
        "tail_drive_std": float(drive.std()),
        "tail_steer_std": float(steer.std()),
        "tail_n": len(t),
        "residual_gt180": int(sum(residual > 180)),
        "residual_lt_minus180": int(sum(residual < -180)),
        "tail_p_range": np.ptp(t[:, 3]).item(),
        "tail_i_range": np.ptp(t[:, 4]).item(),
    }


def review(folder):
    info = json.loads((folder / "fullrate.json").read_text())
    result = json.loads((folder / "result.json").read_text())
    if not (
        result["completed"]
        and result["off"]
        and not info["decoder_errors"]
        and all(u["continuous"] for u in info["units"])
    ):
        raise ValueError("invalid trial")
    with next((folder / "bag").glob("*.mcap")).open("rb") as f:
        vx = [
            row["vx"]
            for _, _, m in make_reader(f).iter_messages(topics=["/trial/sample"])
            if (row := json.loads(m.data[8:].rstrip(b"\0")))["phase"] == "out"
        ]
    refs = commands(folder, None)
    units = []
    for i, tr in enumerate(diagnostics(folder)):
        a = np.loadtxt(
            folder / f"motor_{i + 1}.csv", skiprows=1, delimiter=",", dtype=np.int64
        )
        units.append(inspect(a, tr, refs, i))
    return {
        "run": folder.name,
        "back_half_speed_lag_ms": motion_review(folder)["back"]["half_speed_lag_ms"],
        "approach_mm_s": float(np.median(vx[-6:]) * 1000),
        "rpm": max(abs(r[0][3]) for r in refs.values()) / 1000,
        "units": units,
    }


if __name__ == "__main__":
    root = Path(sys.argv[1])
    print(
        json.dumps(
            [review(root / ("cross-cycle-20261220-" + r)) for r in TRIALS + EXTRA],
            indent=2,
            allow_nan=False,
        )
    )
