"""Offline shadow comparison. Run from repo root with PYTHONPATH=. and the tests root argument."""
import argparse
import io
from pathlib import Path
import subprocess

import numpy as np
from scipy.stats import chi2

from tools.constants.robot_constants import ODOMETRY
from tools.localization import imu_wheel_check as check
from tools.runlog.analysis import read

# Explicit allowlist. No traversal of adjacent trials or aggregate review files.
TRAIN = ("17_straight-cam/run5", "17_polarity-probe/run17", "17_polarity-probe/run18")
NORMAL = (*(f"18_axis-dev12/a{i}" for i in (1, 2, 3)),
          *(f"18_axis-spring2/c{i}" for i in (1, 2, 3)),
          *(f"18_straight-spring2/s{i}" for i in (2, 3, 4)))
FAULT = (*(f"18_axis-spring2/b{i}" for i in (1, 2, 3, 4)),
         "18_straight-spring2/s1", "18_fig8-spring2/h2_t420", "18_fig8-spring2/h2r_t420")
LABEL = "A A' B C D D-single D-pooled".split()


def trial(root, name):
    if name not in TRAIN + NORMAL + FAULT:
        raise ValueError(name)
    _, start, events, channels = read(root / ("2026-12-" + name))
    end, = [e["t"] for e in events if e["event"] == "manual_end"]
    configs = {(v["config"], v["boot"], v["epoch"]) for _, v in channels["odom_pose"]}
    if len(configs) != 1 or configs.pop()[0] != (5 if name in TRAIN else 6):
        raise ValueError("unexpected pose generation")

    def stream(key, fields):
        rows = channels["odom_" + key]
        if any(v.get("validity", 63) & 63 != 63 for _, v in rows):
            raise ValueError(key)
        data = np.array([[v["t_capture_s"], t, v["seq"], *[v[k] for k in fields.split()]]
                         for t, v in rows])
        if not np.isfinite(data).all() or np.any(np.diff(data[:, 0]) <= 0):
            raise ValueError("invalid capture")
        return check.Stream(*data[:, :3].T, data[:, 3:])

    pose = stream("pose", "x_mm y_mm yaw_deg")
    imu = stream("imu", "gx_dps gy_dps gz_dps ax_mps2 ay_mps2 az_mps2")
    counts = stream("counts", "j4 j5 j6")
    ref, _ = check.rest_reference(pose, imu, start)
    c = check.align(imu, counts, ref)
    m = np.column_stack([np.interp(c.time, imu.capture, x) for x in imu.values.T]) - ref
    signs = [ODOMETRY[k]["count_sign"] for k in ("j4", "j5", "j6")]
    j = np.diff(counts.values, axis=0) * signs * check.MM_PER_COUNT / 1000
    j /= np.diff(counts.capture)[:, None]
    data = np.column_stack((c.ready-start, np.rint(c.time*1e6), j, m[:, 3:], np.deg2rad(m[:, 2])))
    idx = np.flatnonzero(c.valid & (c.ready >= start) & (c.ready <= end))
    segments = [data[i] for i in np.split(idx, np.flatnonzero(np.diff(idx) != 1)+1) if i.size]
    return segments, end-start, start, channels


def features(binary, data):
    """Keep the compiled r9 flags and residuals. No bridging output used."""
    buf = io.StringIO()
    np.savetxt(buf, data[:, 1:], fmt=["%.0f"] + ["%.10g"]*7)
    run = subprocess.run([binary], input=buf.getvalue(), capture_output=True, check=True, text=True)
    flags, _, _, _, y, p = np.loadtxt(io.StringIO(run.stdout), ndmin=2).T
    if len(y) != len(data) or (flags >= 0x8000).any():
        raise ValueError("fatal or incomplete interval")
    _, us, j4, j5, j6, ay, ax, _, gz = data.T
    w = -gz
    vx, vy = (j5+j6)/2, j4-.200*w
    # Forward acceleration at centre, lateral at IMU. Body frame rotates.
    a = np.column_stack((ax+.236*w*w+w*vy, ay-w*vx))
    dv = (a[1:]+a[:-1])*.5*np.diff(us)[:, None]*1e-6
    z = np.column_stack((vx, vy+.236*w)) - np.vstack(([0., 0.], dv.cumsum(axis=0)))
    pair = (j5-j6-.160*w)/2
    x, lat = (z[3:]-z[:-3]).T
    dp = pair[3:]-pair[:-3]
    wheels = np.zeros((len(y), 3))
    wheels[3:] = np.column_stack((lat, x+dp, x-dp))
    return flags, np.column_stack((y, p)), wheels


def scores(feature, mean, cov):
    flags, r, wheels = feature
    z = (r-mean)/np.sqrt(cov.diagonal())
    ll = np.column_stack((2*z, -2*z))-2
    sums = np.vstack((np.zeros(4), ll.cumsum(axis=0)))
    cusum = (sums-np.minimum.accumulate(sums, axis=0))[1:].max(axis=1)
    q = np.sum(((r-mean) @ np.linalg.inv(cov))*(r-mean), axis=1)
    held = np.column_stack([check.sustained(x) for x in wheels.T])
    pooled = check.sustained(wheels[:, 1:].mean(axis=1))
    return np.column_stack((flags != 0, np.maximum(check.sustained(r[:, 0])/.16,
                                                  check.sustained(r[:, 1])/.025),
                            cusum, q, held.max(axis=1), abs(wheels).max(axis=1),
                            np.maximum(held[:, 0], pooled)))


def fit(train):
    r = np.vstack([f[1] for f in train])
    mean, cov = r.mean(axis=0), np.cov(r.T)
    limits = 1.25*np.vstack([scores(f, mean, cov) for f in train]).max(axis=0)
    limits[0] = .5
    print("training mean, sd, lag1", mean, np.sqrt(cov.diagonal()),
          [round(np.corrcoef(x[:-1], x[1:])[0, 1], 4) for x in r.T])
    print(LABEL, "limits", limits)
    return mean, cov, limits


def report(root, binary):
    train = [features(binary, seg) for n in TRAIN for seg in trial(root, n)[0]]
    mean, cov, limits = fit(train)
    normal = []
    counts = np.zeros(len(limits), int)
    seconds = 0.
    for name in TRAIN + NORMAL + FAULT:
        segments, duration, start, channels = trial(root, name)
        hits = []
        for seg in segments:
            score = scores(features(binary, seg), mean, cov)
            alarm = score > limits
            edges = alarm & ~np.vstack((np.zeros(len(limits), bool), alarm[:-1]))
            hits.append(np.where(edges, seg[:, :1], np.inf))
            if name in NORMAL:
                normal.append(seg)
                counts += edges.sum(axis=0)
                seconds += seg[-1, 0]-seg[0, 0]
        print(name, round(duration, 4), len(segments), "first",
              np.round(np.vstack(hits).min(axis=0), 5))
    print("normal", seconds, "s", counts, "per h", counts*3600/seconds,
          "95%", np.nan_to_num(chi2.ppf(.025, 2*counts))*1800/seconds,
          chi2.ppf(.975, 2*counts+2)*1800/seconds)
    return normal, (mean, cov, limits), train


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--binary", type=Path, default=Path("tmp/host/fusion_replay"))
    args = parser.parse_args()
    normal, params, train = report(args.root, args.binary)
