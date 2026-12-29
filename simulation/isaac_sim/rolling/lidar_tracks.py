"""Associate anonymous low LiDAR arcs in odom. Colour is unknown at this stage."""

from dataclasses import dataclass, field, replace

import numpy as np

from tools.localization.lidar_objects import MIN_RANGE

from .approach import Cue


class WallScale:
    """Optional sensitivity study, assuming registered odometry and wooden walls.

    Estimate only a common multiplicative offset before searching. Map
    misregistration can be indistinguishable from a range error; never write
    this fit back to a sensor or accumulate it across requests.
    """

    def __init__(self):
        self.estimates = []

    def add(self, stamp, ranges, expected):
        if self.estimates and stamp <= self.estimates[-1][0]:
            return
        # Use independent angular sectors so a dense arc or a single edge
        # cannot set the scale. Exclude map discontinuities and dropouts.
        valid = np.isfinite(ranges) & np.isfinite(expected) & (expected > 0.65) & (expected < 3.75)
        with np.errstate(invalid="ignore", divide="ignore"):
            ratio = ranges / expected
            valid &= (np.abs(ratio - 1) < 0.045) & (np.abs(np.gradient(expected)) < 0.045)
        sectors = []
        for indices in np.array_split(np.arange(len(ratio)), 12):
            m = indices[valid[indices]]
            if len(m) < 18:
                continue
            center = float(np.median(ratio[m]))
            if np.median(np.abs(ratio[m] - center)) < 0.004:
                sectors.append((center, float(np.median(expected[m]))))
        if len(sectors) < 3:
            return
        scales, depth = np.asarray(sectors).T
        center = float(np.median(scales))
        if np.ptp(depth) >= 0.40 and np.percentile(np.abs(scales - center), 75) < 0.003:
            self.estimates.append((stamp, center))

    def finish(self):
        if len(self.estimates) < 8 or self.estimates[-1][0] - self.estimates[0][0] < 0.20:
            return 1.0
        values = np.asarray(self.estimates)[:, 1]
        median = float(np.median(values))
        if np.percentile(np.abs(values - median), 90) > 0.002 or not 0.005 <= abs(median - 1) <= 0.035:
            return 1.0
        return median


def distinct(hits):
    """Combine fragments per ball, never a chain joining adjacent balls."""
    groups = []
    for stamp, xy in sorted(hits, key=lambda h: tuple(h[1])):
        if not np.isfinite([stamp, *xy]).all() or not (0.04 < xy[0] < 1.95 and 0.04 < xy[1] < 2.58):
            continue
        for group in groups:
            if all(np.linalg.norm(p - xy) < 0.018 for _, p in group):
                group.append((stamp, xy))
                break
        else:
            groups.append([(stamp, xy)])
    return [(float(np.mean(t)), np.mean(p, axis=0)) for t, p in (zip(*group) for group in groups)]


@dataclass
class Trail:
    key: int
    samples: list = field(default_factory=list)
    cue: Cue | None = None
    ambiguous: bool = False
    sigma_v: float = 0.0
    motion_prior: bool = False

    def add(self, stamp, point):
        if self.samples and stamp <= self.samples[-1][0]:
            return
        self.samples = [(t, p) for t, p in self.samples if t >= stamp - 1.0]
        self.samples.append((stamp, point))
        if len(self.samples) < 4:
            self.cue = Cue(point, np.zeros(2), stamp, len(self.samples), 0.0)
            return
        t, xy = map(np.asarray, zip(*self.samples))
        # One robust refit suppresses isolated partial arcs and does not
        # let a rejected last return refresh a stale track.
        for iteration in range(2):
            dt = t - t.mean()
            energy = dt @ dt
            if energy < 1e-9:
                return
            v = dt @ (xy - xy.mean(axis=0)) / energy
            p = xy.mean(axis=0) + v * dt[-1]
            error = np.linalg.norm(xy - p - np.outer(t - t[-1], v), axis=1)
            if iteration == 0:
                ok = error <= max(0.005, 3 * np.median(error))
                if not ok[-1] or ok.sum() < 4:
                    return
                t, xy = t[ok], xy[ok]
        rms = float(np.sqrt(np.mean(error**2)))
        self.sigma_v = max(0.00035, rms) / np.sqrt(energy)
        if self.motion_prior and rms > 0.002:
            # A stationary ball in the recorded 0.2 m/s translations had
            # about 16 mm/s apparent motion at p90. Do not extrapolate that
            # entire slope over the approach. Preserve clear lateral motion.
            speed = np.linalg.norm(v)
            floor = 0.016 * min(1.0, (rms - 0.002) / 0.0012)
            v *= np.clip((speed - floor) / 0.010, 0.0, 1.0)
            p = xy.mean(axis=0) + v * dt[-1]
        if np.linalg.norm(v) < 0.004 and np.linalg.norm(v) < 3 * self.sigma_v:
            p, v = xy.mean(axis=0), np.zeros(2)
        self.cue = Cue(p, v, float(t[-1]), len(t), rms)

    def usable(self, now):
        c = self.cue
        return (
            not self.ambiguous
            and c is not None
            and 0 <= now - c.stamp <= 0.10
            and c.frames >= 9
            and c.stamp - self.samples[0][0] >= 0.32
            and c.rms <= 0.007
            and np.linalg.norm(c.velocity) <= 0.16
            and self.sigma_v <= 0.013
        )


class ScanTracks:
    def __init__(self, *, motion_prior=False):
        self.motion_prior = motion_prior
        self.items = []
        self.lost = []
        self.recent = []
        self.serial = 0

    def update(self, stamp, hits):
        points = distinct(hits)
        self.recent = [(t, p) for t, p in self.recent if stamp - t <= 0.40] + points
        # A ball disappearing behind another can still cross the approach.
        # Retain good past fits as obstacles only. They cannot seed a pickup.
        self.lost = [x for x in self.lost if stamp - x.stamp < 1.1]
        for tr in self.items:
            c = tr.cue
            if 0.16 < stamp - c.stamp < 1.1 and c.frames >= 7 and c.rms < 0.008 and tr.sigma_v < 0.025:
                self.lost.append(replace(c, margin=0.035))
        self.items = [tr for tr in self.items if stamp - tr.cue.stamp <= 0.16]
        matches = np.array(
            [
                [
                    np.linalg.norm(tr.cue.at(t) - p) <= 0.022 + 0.15 * max(0.0, t - tr.cue.stamp)
                    for t, p in points
                ]
                for tr in self.items
            ],
            bool,
        ).reshape(len(self.items), len(points))
        for tr, row in zip(self.items, matches):
            if not row.any():
                continue
            if row.sum() != 1 or matches[:, row].sum() != 1:
                tr.ambiguous = True
                continue
            tr.add(*points[int(row.argmax())])
        for j, hit in enumerate(points):
            if not matches[:, j].any():
                tr = Trail(self.serial, motion_prior=self.motion_prior)
                tr.add(*hit)
                self.items.append(tr)
                self.serial += 1

    def candidates(self, now):
        return [tr for tr in self.items if tr.usable(now)]

    def obstacles(self):
        return [tr.cue for tr in self.items if tr.cue.frames >= 4] + self.lost

    def blind_returns(self, origin, now, radius):
        """Recently seen arcs which can no longer be confirmed at close range.

        One such arc can veto a blind drive through its location. Never use
        it to choose a target or to estimate a pickup velocity.
        """
        seen = self.obstacles()
        for stamp, xy in reversed(self.recent):
            if not 0 <= now - stamp <= 0.40 or np.linalg.norm(xy - origin) > MIN_RANGE + radius:
                continue
            if any(np.linalg.norm(xy - q.at(stamp)) < 0.035 for q in seen):
                continue
            hazard = Cue(xy, np.zeros(2), stamp, 1, 0.0, margin=0.035)
            seen.append(hazard)
            yield hazard
