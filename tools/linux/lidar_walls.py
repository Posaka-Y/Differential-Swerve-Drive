"""Planar wall extraction and tracking from a 2D LaserScan (numpy only).

A wall is the line  n . p = d  in the laser frame (n = unit normal pointing
from the laser to the wall, d > 0 = perpendicular distance). For a robot
moving on the floor:
  * change of the normal angle = -(change of robot yaw)   (exact, mount independent)
  * change of d = -(robot displacement along n)           (laser origin; the mount
    lever arm adds r x dyaw, negligible while yaw stays small)
So a wall beside the path gives lateral offset and parallelism; a wall ahead of
the path gives travelled distance. No mount calibration is needed for changes.
"""
import math

import numpy as np

MIN_RANGE_M = 0.10
MAX_RANGE_M = 6.0


def points(angle_min, angle_increment, ranges, max_range=MAX_RANGE_M):
    r = np.asarray(ranges, dtype=float)
    a = angle_min + angle_increment * np.arange(len(r))
    ok = np.isfinite(r) & (r >= MIN_RANGE_M) & (r <= max_range)
    return np.column_stack((r[ok] * np.cos(a[ok]), r[ok] * np.sin(a[ok]))), a[ok]


def fit_line(p):
    """Total least squares -> (normal angle rad, d m, rms m) with d >= 0."""
    c = p.mean(axis=0)
    _, _, vt = np.linalg.svd(p - c, full_matrices=False)
    n = vt[1]
    d = float(n @ c)
    if d < 0:
        n, d = -n, -d
    rms = float(np.sqrt(np.mean((p @ n - d) ** 2)))
    return math.atan2(n[1], n[0]), d, rms


def extract(p, angles, *, gap_m=0.08, min_points=40, min_length_m=0.4, max_rms_m=0.012, split_m=0.02, include_endpoints=False):
    """Split-and-merge on the angular order of the points -> list of walls."""
    walls = []
    if len(p) < min_points:
        return walls
    # Break into contiguous runs (range jumps / missing returns).
    jumps = np.where(np.linalg.norm(np.diff(p, axis=0), axis=1) > gap_m)[0]
    runs = np.split(np.arange(len(p)), jumps + 1)
    stack = [r for r in runs if len(r) >= min_points]
    while stack:
        idx = stack.pop()
        q = p[idx]
        a, b = q[0], q[-1]
        ab = b - a
        L = np.linalg.norm(ab)
        if L < min_length_m:
            continue
        dist = np.abs(ab[0] * (q[:, 1] - a[1]) - ab[1] * (q[:, 0] - a[0])) / L
        k = int(np.argmax(dist))
        if dist[k] > split_m and min_points <= k <= len(idx) - min_points:
            stack += [idx[:k + 1], idx[k:]]
            continue
        if dist[k] > split_m:
            continue
        theta, d, rms = fit_line(q)
        if rms > max_rms_m:
            continue
        fit = dict(normal_deg=math.degrees(theta), d_m=d, rms_m=rms, n=len(idx), length_m=float(L),
                   bearing_deg=float(np.degrees(np.median(angles[idx]))))
        if include_endpoints:
            fit['ends'] = q[[0, -1]]
        walls.append(fit)
    walls.sort(key=lambda w: -w['length_m'])
    return walls


class WallTracker:
    """Keeps the identity of chosen walls between scans (gated on normal angle and distance)."""

    def __init__(self, gate_deg=5.0, gate_m=0.15):
        self.tracks = []          # dicts: name, normal_deg, d_m
        self.gate_deg, self.gate_m = gate_deg, gate_m

    def seed(self, walls, count=2, min_separation_deg=30.0):
        """Pick the longest walls with clearly different directions."""
        for w in walls:
            if len(self.tracks) >= count:
                break
            if all(abs(_wrap(w['normal_deg'] - t['normal_deg'])) >= min_separation_deg for t in self.tracks):
                self.tracks.append(dict(name=f'wall{len(self.tracks)}', normal_deg=w['normal_deg'], d_m=w['d_m'],
                                        seed_bearing_deg=w['bearing_deg'], seed_length_m=w['length_m']))
        return self.tracks

    def refit(self, p, band_m=0.03, min_points=40, max_rms_m=0.012):
        """Track by re-fitting the points near each predicted line (robust to clutter at
        the ends); falls back to None when too few points support the line."""
        out = {}
        for t in self.tracks:
            th = math.radians(t['normal_deg'])
            n = np.array([math.cos(th), math.sin(th)])
            q = p[np.abs(p @ n - t['d_m']) < band_m]
            fit = None
            for band in (band_m, band_m / 2):
                if len(q) < min_points:
                    fit = None
                    break
                theta, d, rms = fit_line(q)
                n = np.array([math.cos(theta), math.sin(theta)])
                fit = dict(normal_deg=math.degrees(theta), d_m=d, rms_m=rms, n=len(q))
                q = q[np.abs(q @ n - d) < band]
            if fit is not None and (fit['rms_m'] > max_rms_m or abs(_wrap(fit['normal_deg'] - t['normal_deg'])) > self.gate_deg
                                    or abs(fit['d_m'] - t['d_m']) > self.gate_m):
                fit = None
            if fit is not None:
                # Along-wall coordinates of the supported ends (tangent = normal rotated +90deg).
                # A real wall end moves by -travel; an end set by the field of view or an
                # occluder does not, so both are reported and the analysis decides.
                along = q @ np.array([-n[1], n[0]])
                fit['length_m'] = float(along.max() - along.min()) if len(q) else 0.0
                fit['s_min_m'] = float(along.min()) if len(q) else None
                fit['s_max_m'] = float(along.max()) if len(q) else None
                t['normal_deg'], t['d_m'] = fit['normal_deg'], fit['d_m']
            out[t['name']] = fit
        return out

    def update(self, walls):
        out = {}
        for t in self.tracks:
            best = None
            for w in walls:
                da = abs(_wrap(w['normal_deg'] - t['normal_deg']))
                dd = abs(w['d_m'] - t['d_m'])
                if da <= self.gate_deg and dd <= self.gate_m and (best is None or w['n'] > best['n']):
                    best = w
            if best is not None:
                t['normal_deg'], t['d_m'] = best['normal_deg'], best['d_m']
            out[t['name']] = best
        return out


def _wrap(a):
    return (a + 180.0) % 360.0 - 180.0


class RightWallStart:
    """Find a stable wall near the survey hint before starting the drive runner."""

    def __init__(self, normal_deg, distance_m):
        self.normal_deg = normal_deg
        self.distance_m = distance_m
        self.samples = []

    def _fit(self, points, band_m, min_points, max_rms_m):
        candidates = []
        offsets = self.distance_m + np.arange(-.25, .251, .01)
        for direction in self.normal_deg + np.arange(-8, 8.1, 2):
            theta = math.radians(direction)
            normal = np.array([math.cos(theta), math.sin(theta)])
            projected = points @ normal
            counts = np.count_nonzero(abs(projected[:, None] - offsets) < band_m, axis=0)
            for idx in np.argsort(counts)[-3:]:
                if counts[idx] < min_points or offsets[idx] < .3:
                    continue
                tracker = WallTracker()
                tracker.tracks.append(dict(name="wall0", normal_deg=direction, d_m=float(offsets[idx])))
                fit = tracker.refit(points, band_m=band_m, min_points=min_points,
                                    max_rms_m=max_rms_m)["wall0"]
                if (fit and fit["length_m"] >= .6 and fit["d_m"] >= .3
                        and abs(fit["d_m"] - self.distance_m) <= .25
                        and abs(_wrap(fit["normal_deg"] - self.normal_deg)) <= 8):
                    candidates.append(fit)
        if not candidates:
            return None
        best = max(candidates, key=lambda fit: (fit["n"], fit["length_m"]))
        if any(fit["n"] >= .8 * best["n"]
               and (abs(fit["d_m"] - best["d_m"]) > .06
                    or abs(_wrap(fit["normal_deg"] - best["normal_deg"])) > 3)
               for fit in candidates):
            return None
        return best

    def update(self, points, *, band_m, min_points, max_rms_m):
        fit = self._fit(points, band_m, min_points, max_rms_m)
        if fit is None:
            self.samples.clear()
            return None
        if self.samples:
            first = self.samples[0]
            if abs(fit["d_m"] - first["d_m"]) > .025 or abs(_wrap(fit["normal_deg"] - first["normal_deg"])) > 2:
                self.samples.clear()
        self.samples.append(fit)
        if len(self.samples) < 8:
            return None
        normal = self.normal_deg + float(np.median([_wrap(s["normal_deg"] - self.normal_deg) for s in self.samples]))
        return dict(name="wall0", normal_deg=_wrap(normal),
                    d_m=float(np.median([s["d_m"] for s in self.samples])))
