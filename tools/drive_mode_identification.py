"""Offline, per-module identification of 20 ms closed-loop sampled dynamics."""

import argparse
import json
import struct
from pathlib import Path

import numpy as np

from tools.current_size import records
from tools.usb_margin import Decoder, reads

RUNS = ("042214-1dfd94d7", "045244-aaf32a10", "060349-e76f31ed")
SCALE = np.array([8 / 11, 32 / 11])  # motor mode rpm -> steer axis and wheel rpm


def read_run(root, run):
    folder = root / ("cross-cycle-20261220-" + run)
    result = json.loads((folder / "result.json").read_text())
    if not (result["completed"] and result["off"]):
        raise ValueError(run)
    decoder = Decoder()
    units = [[], [], []]
    for _, data in reads(folder / "bag/bag_0.mcap"):
        for packet in decoder.feed(data):
            for kind, d in records(packet):
                if kind != 0x92 or len(d) != 75:
                    continue
                ident, dlc, ms = struct.unpack_from("<HBI", d, 8)
                if not 0x5A1 <= ident <= 0x5A3 or dlc != 64:
                    continue
                flags = d[71]
                if flags != 7 or any(d[73:75]) or max(d[45:47]) > 1:
                    continue
                a, b, f, g, m, n = struct.unpack_from("<6h", d, 27)
                units[ident - 0x5A1].append(
                    [
                        ms,
                        (m + n) / 38,
                        (m - n) / 38,
                        (f + g) / 2,
                        (f - g) / 2,
                        (a + b) / 2,
                        (a - b) / 2,
                    ]
                )
    if not all(units):
        raise ValueError("missing trace or decoder errors")
    return [np.array(x, dtype=float) for x in units], decoder.drops


def windows(data, steps):
    rows = np.lib.stride_tricks.sliding_window_view(data, steps + 1, axis=0).transpose(
        0, 2, 1
    )
    return rows[(np.diff(rows[:, :, 0], axis=1) == 20).all(axis=1)]


def fit(rows, col, coupled):
    x = np.column_stack(
        [rows[:, 0, 1:3], rows[:, 0, col : col + 2], np.ones(len(rows))]
    )
    weights = np.zeros((5, 2))
    for j in range(2):
        use = list(range(5)) if coupled else [j, j + 2, 4]
        coef, _, rank, _ = np.linalg.lstsq(x[:, use], rows[:, 1, j + 1], rcond=None)
        if rank < len(use):
            raise ValueError("rank deficient")
        weights[use, j] = coef
    return weights


def predict(rows, col, weights):
    v = rows[:, 0, 1:3].copy()
    if weights is not None:
        for sample in rows[:, :-1].transpose(1, 0, 2):
            v = v @ weights[:2] + sample[:, col : col + 2] @ weights[2:4] + weights[4]
    return (v - rows[:, -1, 1:3]) * SCALE


def scores(errors):
    return {
        k: np.sqrt(np.mean(np.concatenate(v) ** 2, axis=0)).tolist()
        for k, v in errors.items()
    }


def compare(train, test, col):
    models, quality = [], {}
    for runs in zip(*train):
        w = np.concatenate([windows(data, 1) for data in runs])
        models.append({"hold": None, "A": fit(w, col, False), "B": fit(w, col, True)})
    for steps in (1, 5):
        errors = {name: [] for name in models[0]}
        for data, params in zip(test, models):
            w = windows(data, steps)
            for name, mat in params.items():
                errors[name].append(predict(w, col, mat))
        quality[str(20 * steps)] = {
            "n": [len(e) for e in errors["A"]],
            "pooled": scores(errors),
            "by_unit": [
                scores({k: [v[i]] for k, v in errors.items()}) for i in range(3)
            ],
        }
    return {
        "metrics": quality,
        "models": [
            {
                k: {
                    "matrix": m.tolist(),
                    "radius": float(max(abs(np.linalg.eigvals(m[:2])))),
                }
                for k, m in p.items()
                if m is not None
            }
            for p in models
        ],
    }


def analyse(root):
    runs, drops = zip(*(read_run(root, r) for r in RUNS))
    output = {"runs": list(RUNS), "decoder_drops": drops, "coverage": []}
    for run in runs:
        output["coverage"].append(
            [
                {
                    "n": len(x),
                    "pairs": len(windows(x, 1)),
                    "max_abs_rpm": np.max(abs(x[:, 1:3] * SCALE), axis=0).tolist(),
                    "moving_steer": int(sum(abs(x[:, 1] * SCALE[0]) > 5)),
                    "excited_pairs": int(
                        sum(abs(windows(x, 1)[:, 0, 1] * SCALE[0]) > 5)
                    ),
                    "simultaneous": int(
                        sum(
                            (abs(x[:, 1] * SCALE[0]) > 5)
                            & (abs(x[:, 2] * SCALE[1]) > 5)
                        )
                    ),
                }
                for x in run
            ]
        )
    for key, col in [("feedback", 3), ("command", 5)]:
        output[key] = compare(runs[:2], runs[2], col)
        output[key]["clean_only"] = compare(runs[1:2], runs[2], col)["metrics"]
        output[key]["forward_check"] = compare(runs[:1], runs[1], col)["metrics"]
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    print(json.dumps(analyse(parser.parse_args().root), indent=2, allow_nan=False))
