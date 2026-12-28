"""Use historical stationary-ball detections as a correlated error stress test.

Read only through the existing detector adapter. Keep the two drive sequences
separate. No identifiers, paths or scan payloads are exported in the report.
"""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools.localization.lidar_objects import moving

from .lidar_tracks import ScanTracks

NAMES = ("obj_back06", "obj_fwd06")


@dataclass(frozen=True)
class Replay:
    name: str
    stamps: np.ndarray
    errors: np.ndarray
    start: float

    def at(self, t):
        # Align the original forward +X with south (-Y). Keep the measured
        # drift in that fixed start frame throughout one synthetic sweep.
        dx, dy = (np.interp(self.start + t - 0.75, self.stamps, row) for row in self.errors.T)
        return np.array([dy, -dx])


def measure(folder):
    rows, (begin, end) = moving(Path(folder))
    by_time = defaultdict(list)
    for t, kind, x, y, *_ in rows:
        if kind == "ball":
            by_time[t].append(np.array([x, y]))
    bank = ScanTracks()
    centres = []
    estimates = []
    for t, hits in sorted(by_time.items()):
        # A translation only, so both recordings lie in the search area.
        bank.update(t, [(t, xy + [0.0, 1.0]) for xy in hits])
        eligible = bank.candidates(t + 0.015)
        if len(eligible) == 1:
            c = eligible[0].cue
            estimates.append([t - begin, *c.velocity, *(c.at(t + 3.5) - [0.0, 1.0])])
        # The error trace needs a unique raw detection. Retain ambiguous
        # scans in the tracker statistics but not in the interpolation.
        if len(hits) == 1:
            centres.append([t - begin, *hits[0]])
    centres = np.asarray(centres)
    estimates = np.asarray(estimates)
    reference = centres[centres[:, 0] < -0.25, 1:]
    if len(reference) < 30:
        raise ValueError("a stationary reference before translation is required")
    anchor = np.median(reference, axis=0)
    active = centres[(centres[:, 0] >= 0) & (centres[:, 0] <= end - begin)]
    if len(active) < 80 or np.diff(active[:, 0]).max() > 0.100:
        raise ValueError("a continuous recording of the stationary ball is required")

    def describe(subset):
        return {
            "n": len(subset),
            "speed_mm_s": np.percentile(
                np.linalg.norm(subset[:, 1:3], axis=1) * 1000, [50, 90, 100]
            ).tolist(),
            "forecast_3_5s_mm": np.percentile(
                np.linalg.norm(subset[:, 3:] - anchor, axis=1) * 1000, [50, 90, 100]
            ).tolist(),
        }

    report = {
        "scans_with_ball": len(by_time),
        "non_unique_scans": sum(len(hits) != 1 for hits in by_time.values()),
        "single_during_travel": len(active),
        "position_std_mm": (np.std(active[:, 1:], axis=0) * 1000).tolist(),
        "before": describe(estimates[estimates[:, 0] < 0]),
        "during": describe(estimates[(estimates[:, 0] >= 0) & (estimates[:, 0] <= end - begin)]),
    }
    return (active[:, 0], active[:, 1:] - anchor), report


def load(folder):
    return {name: measure(Path(folder) / name)[0] for name in NAMES}


def window(records, seed):
    """Time-matched extraction, not independent white perturbations."""
    name = NAMES[seed % 2]
    times, errors = records[name]
    start = np.random.default_rng(seed + 3_000_000).uniform(times[0], times[-1] - 1.65)
    return Replay(name, times, errors, start)
