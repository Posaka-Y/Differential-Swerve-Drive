"""Compare the cue-dependent policy with time-only and fixed-action controls."""

import argparse
import json
from pathlib import Path

import numpy as np

from .departure import DURATION, FORMAT, KEYS, encode, predict, read_layers
from .turn_train import metrics, sample


def compare(work):
    layers = read_layers(work / "departure.json")
    # Fix the action at the centre of the training normalization, without
    # fitting any parameters on the evaluation or wheel-driven runs.
    constant = predict(layers, np.zeros((1, 4)))
    frozen = {"format": FORMAT + "-fixed", "action": constant.tolist()}
    (work / "fixed.json").write_text(json.dumps(frozen, indent=2, allow_nan=False) + "\n")
    seed = 6731
    starts = sample(np.random.default_rng(seed), 2048)
    adaptive = predict(layers, encode(starts))
    old = np.zeros_like(adaptive)
    old[:, 0] = 10.0  # rounds to the original 3.68 s
    time_only = np.zeros_like(adaptive)
    time_only[:, 0] = adaptive[:, 0]
    controls = {
        "old": old,
        "time_only": time_only,
        "fixed": np.broadcast_to(constant, adaptive.shape),
        "adaptive": adaptive,
    }
    report = {}
    for key, action in controls.items():
        rows = [metrics(starts[i : i + 64], action[i : i + 64], 1841) for i in range(0, len(starts), 64)]
        _, ok, duration, peaks = (np.concatenate(arrays) for arrays in zip(*rows))
        savings = (DURATION - duration) * ok
        report[key] = {
            "seed": seed,
            "n": len(ok),
            "accepted": int(ok.sum()),
            "mean_saving_s": float(savings.mean()),
            "min_duration_s": float(duration.min()),
            "max_duration_s": float(duration.max()),
            "peaks": dict(zip(KEYS, peaks.max(axis=0).tolist())),
        }
        print(key, report[key], flush=True)
    (work / "paths.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    compare(ap.parse_args().work)
