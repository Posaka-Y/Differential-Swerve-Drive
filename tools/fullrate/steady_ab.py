"""Offline DEV6 steady-state identification. Read only, no hardware access."""

import json
import struct
from tools.fullrate.decode import batches
import sys
from pathlib import Path

import numpy as np

from tools.drive_mode_identification import SCALE, Decoder, fit, reads, records, scores

RUN = "cross-cycle-20261220-061605-c79d4f9d"
HORIZONS = (1, 5, 20, 100)


def commands(folder, expected_count=7060, *, wide=False):
    decoder = Decoder()
    refs = {}
    for _, data in batches(folder):
        for packet in decoder.feed(data):
            for kind, d in records(packet):
                if kind not in (0x91, 0x95):
                    continue
                b, h = (56, 48) if kind == 0x91 else (32, 32)
                if d[b - 3] and d[b - 2]:
                    seq = struct.unpack_from("<I", d, 16)[0]
                    if (not wide and seq > 65535) or seq in refs:
                        raise ValueError("ambiguous sequence")
                    refs[seq] = [
                        struct.unpack_from("<5i", d, b + i * h) for i in range(3)
                    ]
    if (
        not refs
        or decoder.drops
        or sorted(refs) != list(range(1, len(refs) + 1))
        or (expected_count is not None and len(refs) != expected_count)
    ):
        raise ValueError("incomplete command stream")
    return refs


def plateaus(a, refs, i, rpm=30, min_samples=2000, *, signs=None):
    # Only first samples carry exact sequence information. Find both end anchors.
    heads = a[a[:, 2] == 0]
    target = np.array([refs[n][i] for n in heads[:, 1]])
    for sign in signs or ((-1, 1) if i == 0 else (1, -1)):
        # One acceleration LSB changes speed by 0.000005 rpm over 5 ms.
        # The complete command must still be identical throughout the plateau.
        idx = np.flatnonzero(
            (target[:, 3] == sign * rpm * 1000) & (np.abs(target[:, 4]) <= 1)
        )
        if len(idx) < 2 or not np.all(np.diff(idx) == 1):
            raise ValueError("ambiguous cruise")
        start, end = heads[idx[[0, -1]], 1]
        if any(refs[k][i] != refs[start][i] for k in range(start, end + 1)) or any(
            refs[start][i][1:3]
        ):
            raise ValueError("reference changed")
        lo, hi = heads[idx[0], 0] + 500, heads[idx[-1], 0] - 500
        x = a[(a[:, 0] >= lo) & (a[:, 0] <= hi)]
        if len(x) < min_samples or not np.all(np.diff(x[:, 0]) == 1):
            raise ValueError("short or discontinuous")
        x = x[np.all(x[:, 4:7] == 1, axis=1)]

        def modes(j, divisor, x=x):
            return [
                (x[:, j] + x[:, j + 1]) / divisor,
                (x[:, j] - x[:, j + 1]) / divisor,
            ]

        yield np.column_stack([x[:, 0], *modes(11, 38), *modes(9, 2), *modes(7, 2)])


def starts(x, h):
    # Rows are strictly increasing integer milliseconds after freshness filtering.
    return np.flatnonzero(x[h:, 0] - x[:-h, 0] == h)


def evaluate(train, test, col):
    models = []
    errors = {h: {k: [] for k in ("hold", "A", "B")} for h in HORIZONS}
    for x, y in zip(train, test):
        j = starts(x, 1)
        pairs = np.stack((x[j], x[j + 1]), axis=1)
        m = {k: fit(pairs, col, k == "B") for k in ("A", "B")}
        models.append(
            dict(
                pairs=len(j),
                radius={
                    k: float(max(abs(np.linalg.eigvals(w[:2])))) for k, w in m.items()
                },
                **{k: w.tolist() for k, w in m.items()},
            )
        )
        for h, out in errors.items():
            idx = starts(y, h)
            if not len(idx):
                raise ValueError("no complete test windows")
            truth = y[idx + h, 1:3]
            out["hold"].append((y[idx, 1:3] - truth) * SCALE)
            for name, w in m.items():
                v = y[idx, 1:3]
                for step in range(h):
                    v = v @ w[:2] + y[idx + step, col : col + 2] @ w[2:4] + w[4]
                out[name].append((v - truth) * SCALE)
    return {
        "models": models,
        "metrics": {
            h: {
                "n": list(map(len, e["A"])),
                "pooled": scores(e),
                "units": [scores({k: [v[i]] for k, v in e.items()}) for i in range(3)],
            }
            for h, e in errors.items()
        },
    }


def analyse(folder):
    info = json.loads((folder / "fullrate.json").read_text())
    if (
        folder.name != RUN
        or info["decoder_errors"]
        or not all(u["continuous"] for u in info["units"])
    ):
        raise ValueError("wrong trial or invalid reconstruction")
    refs = commands(folder)
    legs = []
    for i in range(3):
        a = np.loadtxt(
            folder / f"motor_{i + 1}.csv", delimiter=",", skiprows=1, dtype=np.int64
        )
        if len(a) != info["units"][i]["records"] or not np.all(np.diff(a[:, 0]) == 1):
            raise ValueError("incomplete CSV")
        legs.append(sorted(plateaus(a, refs, i), key=lambda x: x[0, 0]))
    result = {
        "run": RUN,
        "legs": [
            [
                {
                    "ms": x[[0, -1], 0].astype(int).tolist(),
                    "fresh": len(x),
                    "mean_rpm": (x[:, 1:3] * SCALE).mean(0).tolist(),
                    "std_rpm": (x[:, 1:3] * SCALE).std(0).tolist(),
                }
                for x in pair
            ]
            for pair in legs
        ],
    }
    out, back = zip(*legs)

    def aligned(runs, direction):
        aligned_runs = []
        for i, x in enumerate(runs):
            y = x.copy()
            y[:, [2, 4, 6]] *= direction * (1 if i == 0 else -1)
            aligned_runs.append(y)
        return aligned_runs

    def part(first):
        return [
            np.vstack(
                [
                    x[
                        (x[:, 0] < (x[0, 0] + x[-1, 0]) / 2 - 50)
                        if first
                        else (x[:, 0] > (x[0, 0] + x[-1, 0]) / 2 + 50)
                    ]
                    for x in pair
                ]
            )
            for pair in legs
        ]

    for k, col in [("feedback", 3), ("command", 5)]:
        result[k] = {
            key: evaluate(train, test, col)
            for key, train, test in [
                ("out_to_back", out, back),
                ("back_to_out", back, out),
                ("both", part(True), part(False)),
                ("aligned_out_to_back", aligned(out, 1), aligned(back, -1)),
                ("aligned_back_to_out", aligned(back, -1), aligned(out, 1)),
            ]
        }
    return result


if __name__ == "__main__":
    print(json.dumps(analyse(Path(sys.argv[1])), indent=2, allow_nan=False))
