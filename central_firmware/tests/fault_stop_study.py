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
    tested = 0
    counts = np.zeros(len(limits), int)
    seconds = 0.
    for name in TRAIN + NORMAL + FAULT:
        segments, duration, _, _ = trial(root, name)
        hits = []
        for seg in segments:
            score = scores(features(binary, seg), mean, cov)
            alarm = score > limits
            edges = alarm & ~np.vstack((np.zeros(len(limits), bool), alarm[:-1]))
            hits.append(np.where(edges, seg[:, :1], np.inf))
            if name in NORMAL:
                normal.append(seg)
                tested += len(seg)
                counts += edges.sum(axis=0)
                seconds += seg[-1, 0]-seg[0, 0]
        first = np.vstack(hits).min(axis=0)
        print(name, round(duration, 4), len(segments), "first", np.round(first, 5))
        if name == FAULT[-1]:
            assert abs(first[0]-12.09715) < .001 and duration-first[0] >= .250
        if name == FAULT[-2]:
            assert len(segments) == 2 and np.isinf(first[0])
    assert tested == 10904 and counts[0] == 0
    print("normal", seconds, "s", counts, "per h", counts*3600/seconds,
          "95%", np.nan_to_num(chi2.ppf(.025, 2*counts))*1800/seconds,
          chi2.ppf(.975, 2*counts+2)*1800/seconds)
    return normal, (mean, cov, limits), train



def compare(binary, normal, params, train):
    mean, cov, limits = params
    # Gaussian null with empirical cross-axis covariance, but no time correlation.
    rng = np.random.default_rng(71220)
    r = rng.multivariate_normal(mean, cov, size=180000)
    wheels = rng.multivariate_normal(np.zeros(3), np.cov(np.vstack([f[2] for f in train]).T),
                                     size=len(r))
    iid = scores((np.zeros(len(r)), r, wheels), mean, cov)
    iid[:, 0] = iid[:, 1]
    print("iid 1h crossings", (iid > np.r_[1., limits[1:]]).sum(axis=0),
          "C exact samples/h", len(r)*np.exp(-limits[3]/2))
    # 10 injection times per axis per trial. Exclude already-high levels at onset.
    for axis in range(3):
        delays, correct, contaminated = [], [], np.zeros(len(limits), int)
        for seg in normal:
            for i in rng.choice(np.arange(20, len(seg)-20), 10, replace=False):
                sample = seg[:i+17].copy()
                sample[i:, 2+axis] += rng.choice([-.4, .4])
                f = features(binary, sample)
                active = scores(f, mean, cov) > limits
                # Measure incremental sensitivity, separately from full-run false alarms.
                contaminated += active[i-1]
                edges = active[i:] & ~active[i-1:-1]
                t = (sample[i:, 0]-sample[i, 0])*1000
                dt = np.where(edges, t[:, None], np.inf).min(axis=0)
                delays.append(np.where(active[i-1], np.inf, dt))
                if np.isfinite(delays[-1][4]):
                    k = i + np.argmax(edges[:, 4])
                    v = f[2][k-1:k+1]
                    held = np.where(v[0]*v[1] > 0, abs(v).min(axis=0), 0)
                    correct.append(np.argmax(held) == axis)
        print("J", 4+axis, "D top axis", sum(correct), "/", len(correct),
              "already active", contaminated)
        for label, dt in zip(LABEL, np.array(delays).T):
            ok = dt[np.isfinite(dt)]
            print(label, len(ok), np.round(np.percentile(ok, [0, 50, 95, 100]), 2) if len(ok) else "-")

    # Single-axis noiseless step predictions at the original cadence.
    for axis in range(3):
        row = np.zeros((50, 9))
        row[:, 0] = .02*np.arange(50)
        row[:, 1] = row[:, 0]*1e6
        row[20:, 2+axis] = .4
        a = scores(features(binary, row), mean, cov) > limits
        print("ideal J", 4+axis, np.where(a[20:], 20*np.arange(30)[:, None], np.inf).min(axis=0))
    # Test the exact fusion deadline with otherwise valid samples.
    for gap in [30000, 30001]:
        data = np.zeros((3, 9))
        data[:, 1] = [0, gap, gap+10000]
        try:
            features(binary, data)
        except ValueError as e:
            if gap != 30001 or "fatal" not in str(e):
                raise
        else:
            assert gap == 30000
    print("30 ms boundary OK")


def braking(root, binary):
    """Counterfactual kinematic sensitivity, not a plant or a replayed brake."""
    from itertools import product
    from tools.localization.drive_fk_check import STEER_OFFSET_DEG, WHEEL_RADIUS_M

    (seg,), _, start, channels = trial(root, FAULT[-1])
    hit = seg[np.flatnonzero(features(binary, seg)[0])[0], 0]
    t0, state = next((t-start, v) for t, v in reversed(channels["trajectory_fb"])
                     if t-start < 12.05585)
    tangent = complex(state["vx_ff"], state["vy_ff"])
    tangent /= abs(tangent)
    origin = complex(state["local_x_m"]-state["ref_x_m"],
                     state["local_y_m"]-state["ref_y_m"])
    # Use measured 3-wheel FK up to detection, last transmitted allocation afterwards.
    def fk(t, kind):
        v = []
        for n, offset in enumerate(STEER_OFFSET_DEG, 1):
            stamp, u = next((a-start, u) for a, u in reversed(channels[f"u{n}_{kind}"])
                            if a-start <= t)
            assert t-stamp < .030 and not u.get("errors", 0)
            v.append(u["wheel_rpm"] * (2*np.pi*WHEEL_RADIUS_M/60)
                     * np.exp(1j*np.deg2rad(u["steer_deg"]+offset)))
        yaw = next(v["yaw_deg"] for a, v in reversed(channels["odom_pose"]) if a-start <= t)
        zero = next(v["yaw_deg"] for a, v in reversed(channels["odom_pose"]) if a <= start)
        return np.mean(v) * np.exp(1j*np.deg2rad(yaw-zero))

    ts = np.linspace(t0, hit, 53)
    path = origin + np.r_[0, np.cumsum([fk(t, "state") for t in ts[:-1]]*np.diff(ts))]
    cmd = fk(hit, "cmd")
    print("t0, hit, last cmd, pre-stop relative mm", t0, hit, cmd, path[-1]*1000/tangent)
    # Flat, uniform deceleration bound. Effective mass ratio includes rolling inertia.
    # Hold the last direction. No yaw growth or differential tire slip in this sweep.
    out = []
    for delay, mu, inertia, saturation in product((.010, .030, .050), (.2, .45, .8),
                                                  (1., 1.3), (.5, 1.)):
        a = min(mu*9.81, 4*saturation)/inertia
        time = delay + abs(cmd)/a
        reach = cmd*(delay+.5*abs(cmd)/a)
        cross = abs((np.r_[path, path[-1]+reach]/tangent).imag).max()
        out.append([delay, mu, inertia, saturation, time, abs(reach)*1000, cross*1000])
    print("brake min/median/max", np.percentile(out, [0, 50, 100], axis=0))
    print("nominal", next(x for x in out if x[:4] == [.010, .45, 1., 1.]))
    return path/tangent, cmd/tangent, np.array(out)


def challenge(root, binary, normal, params, path, cmd, runs):
    mean, cov, limits = params
    # Ranking diagnostic only. No operating threshold selected from test data.
    peaks = np.vstack([scores(features(binary, s), mean, cov).max(axis=0) for s in normal])
    (h2r,), _, _, _ = trial(root, FAULT[-1])
    values = scores(features(binary, h2r), mean, cov)
    pre = h2r[:, 0] < 12.0846
    print("h2r pre / normal max (excluding binary A)",
          values[pre, 1:].max(axis=0)/peaks[:, 1:].max(axis=0))
    print("h2r first above all negatives", np.where(
        values > np.maximum(peaks.max(axis=0), values[pre].max(axis=0)),
        h2r[:, :1], np.inf).min(axis=0))

    # A slow, persistent bias in J4. The introduced position error integrates
    # to >50 mm while the change over 100 ms remains well below 0.16 m/s.
    drift = []
    for seg in normal:
        sub = seg[50:151].copy()
        t = (sub[:, 1]-sub[0, 1])*1e-6
        fault = .15*np.clip(t-.4, 0, 1.)
        sub[:, 2] += fault
        f = features(binary, sub)
        alarms = scores(f, mean, cov) > limits
        drift.append([np.dot(fault[1:], np.diff(t))*1000, abs(f[1][:, 0]).max(),
                      alarms[:, 0].any(), alarms[:, 4].any()])
    print("bias mm, peak Y, A and D", np.min(drift, axis=0), np.max(drift, axis=0))
    # Vary velocity direction during braking. Reject demands above the
    # translational friction circle. This is a counterexample, not tire data.
    cases = []
    for delay, mu, _, _, total, _, _ in runs:
        duration = total-delay
        t = np.linspace(0., duration, 1001)
        for omega in (-1.5, -.5, 0., .5, 1.5):
            accel = np.hypot(abs(cmd)/duration, omega*abs(cmd))
            if accel > mu*9.81+1e-9:
                continue
            velocity = cmd*(1-t/duration)*np.exp(1j*omega*t)
            step = (velocity[1:]+velocity[:-1])*.5*np.diff(t)
            trajectory = np.r_[path, path[-1]+cmd*delay+np.r_[0., step.cumsum()]]
            cases.append([abs(trajectory.imag).max()*1000, omega, delay, mu, total, accel])
    print("direction sweep", len(cases), sum(c[0] > 50 for c in cases),
          "median", np.median(np.array(cases)[:, 0]), "worst", max(cases))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--binary", type=Path, default=Path("tmp/host/fusion_replay"))
    args = parser.parse_args()
    normal, params, train = report(args.root, args.binary)
    compare(args.binary, normal, params, train)
    challenge(args.root, args.binary, normal, params, *braking(args.root, args.binary))
