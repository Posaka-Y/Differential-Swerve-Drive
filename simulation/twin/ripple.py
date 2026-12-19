"""Offline, steady 30 rpm only. First argument is the calibration run."""

import argparse
import ctypes as ct
import itertools
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from scipy.signal import periodogram

from .replay import DRIVE, LIFTED, ROOT, RPM

RATIO = DRIVE["drive_ratio"]
SCALE = RATIO / 38
SIGN = np.array([1, -1, -1])


def corr(x, y):
    return np.corrcoef(x, y)[0, 1]


def harmonic(x, angle, orders):
    """Fraction of variance locked to one or more orders (angles in radians)."""
    phase = (np.asarray(angle).reshape(len(x), -1, 1) * np.atleast_1d(orders)).reshape(
        len(x), -1
    )
    design = np.column_stack((np.ones(len(x)), np.sin(phase), np.cos(phase)))
    fit = design @ np.linalg.lstsq(design, x, rcond=None)[0]
    return 1 - (x - fit).var() / x.var()


def difference(raw, ms):
    dt = np.diff(ms.astype(float))
    delta = (np.diff(raw.astype(float), axis=0) + 4096) % 8192 - 4096
    return delta * (60000 / 8192) / dt[:, None]


def spectrum(t, x):
    # Nominal cadence; use contiguous records only, no gap filling.
    dt = np.median(np.diff(t))
    pieces = np.split(np.arange(len(t)), np.flatnonzero(np.diff(t) > 1.5 * dt) + 1)
    i = max(pieces, key=len)
    f, p = periodogram(x[i], (len(i) - 1) / (t[i[-1]] - t[i[0]]), axis=0)
    return f, p / p.sum(axis=0), len(i)


def fractions(f, p, edges):
    return np.array(
        [p[(f >= a) & (f < b)].sum(axis=0) for a, b in itertools.pairwise(edges)]
    )


def summary(t, x):
    f, p, _n = spectrum(t, x)
    return (
        x.std(0),
        fractions(f, p, [0, 2, 10, np.inf]),
        np.corrcoef(x.T)[np.triu_indices(3, 1)],
    )


def fit(t, x):
    """Per-wheel RMS for slow motion and two broadened rotor lines."""
    f, p, _ = spectrum(t, x)
    return np.sqrt(fractions(f, p, [0, 25, 70, np.inf])) * x.std(0)


def ripple(t, rms, seed=7):
    """Observation residual in wheel rpm, signed forward. Never integrate as pose."""
    rng = np.random.default_rng(seed)
    result = np.zeros((len(t), 3))
    rotor_hz = 30 / RATIO * 19 / 60
    for amp, center, width in zip(rms, (0, 14 * rotor_hz, 28 * rotor_hz), (3, 3, 5)):
        # Independent random phases. Evaluate before decimation at the requested times.
        freq = rng.normal(center, width, (96, 3))
        phase = rng.uniform(0, 2 * np.pi, (96, 3))
        result += (
            amp
            * np.cos(t[:, None, None] * 2 * np.pi * freq + phase).sum(1)
            / np.sqrt(48)
        )
    return result


def motor(a, inside, calibration, train):
    for j in range(3):
        m = inside(a["motor_t"]) & (a["motor_unit"] == j + 1)
        ms = a["motor_ms"][m]
        raw = a["motor_angle_raw"][m]
        angle = raw * (2 * np.pi / 8192)
        rpm = a["motor_rpm_raw"][m].astype(float)
        current = a["motor_feedback_raw"][m]
        ok = np.diff(ms) == 20
        mid = (rpm[1:] + rpm[:-1]) / 2
        rate = difference(raw, ms)
        x, y = ((v[ok] @ [1, -1]) * SCALE for v in (rate, mid))
        print(
            "angle",
            j + 1,
            len(ms),
            ok.sum(),
            x.std(),
            y.std(),
            corr(x, y),
            "rpm",
            rpm.mean(0),
            rpm.std(0),
            "I",
            np.nanstd(current, 0),
        )
        for k in range(2):
            b = angle[:, k]
            v = rpm[:, k]
            print(
                "orders",
                np.array([harmonic(v, b, h) for h in [1, 7, 14, 28, 42, 84, [14, 28]]]),
                "I14+28",
                harmonic(current[:, k], b, [14, 28]),
            )
        w = rpm @ [1, -1] * SCALE
        # Additional falsification: preserve absolute rotor phase across runs.
        phase = (angle[:, :, None] * [14, 28]).reshape(len(w), 4)
        h = np.column_stack((np.sin(phase), np.cos(phase)))
        h -= h.mean(0)
        if train:
            calibration[j] = np.linalg.lstsq(h, w - w.mean(), rcond=None)[0]
        if j in calibration:
            print("fixed phase R2", 1 - (w - h @ calibration[j]).var() / w.var())
        age = a["motor_age_raw"][m].astype(float)
        adjusted = rate * 20 / (20 - np.diff(age, axis=0))
        corrected = adjusted[ok] @ [1, -1] * SCALE
        print("age adjusted", corrected.std(), corr(corrected, y))
        # Approximate wheel angle from integrated differential rotor increments.
        step = np.diff(angle, axis=0) / (2 * np.pi)
        step += np.round(mid * np.diff(ms)[:, None] / 60000 - step)
        theta = np.r_[0, np.cumsum(step @ [1, -1])] * np.pi * RATIO / (3591 / 187)
        print(
            "wheel1,11,55",
            np.array([harmonic(w, theta, h) for h in [1, 11, 55]]),
            "pair14+28",
            harmonic(w, angle, [14, 28]),
            "drive current",
            np.nanstd(current @ [0.5, -0.5]),
        )


def burst(a, leg):
    for cmd, fb in zip(a["burst_cmd_raw"][leg], a["burst_current"][leg]):
        u, y = (v @ [0.5, -0.5] for v in (cmd, fb))
        # Late part of launch only. Remove linear ramp, retain missing mask.
        t = np.arange(905) / 1000
        good = np.isfinite(y + u) & (t >= 0.6)
        power = []
        for v in (u, y):
            r = v[good] - np.polyval(np.polyfit(t[good], v[good], 1), t[good])
            # Projection on actual timestamps, including holes.
            f = np.arange(10, 501)
            p = abs(np.exp(2j * np.pi * np.outer(f, t[good])) @ r) ** 2
            power.append(
                (
                    int(f[p.argmax()]),
                    round(r.std(), 2),
                    round(p[(f >= 40) & (f <= 105)].sum() / p.sum(), 3),
                )
            )
        print("burst", np.isfinite(y + u).sum(), good.sum(), power)


def analyze(path, rms=None, calibration=None):
    if calibration is None:
        calibration = {}
    meta = json.loads(path.with_suffix(".json").read_text())
    with np.load(path) as data:
        a = {k: data[k] for k in data if not k.startswith("scan")}
    low_out = None
    for leg, name in enumerate(("out", "back")):
        start, end = meta["legs"][name]["interval_s"]

        def inside(t, start=start, end=end):
            return (start + 1 < t) & (t < end - 1)

        m = inside(a["drive_t"])
        t = a["drive_t"][m]
        x = a["wheel_rad_s"][m] * RPM * SIGN
        s = np.unwrap(a["steer_rad"][m], axis=0)
        od = np.interp(t, a["odom_t"], a["odom_twist"][:, 0]) * 1000
        pos = np.interp(t, a["odom_t"], a["odom_pose"][:, 0])
        print(
            path.parent.name,
            name,
            len(t),
            spectrum(t, x)[2],
            "max",
            abs(x - 30 * (1 - 2 * leg)).max(),
        )
        print("measured", *summary(t, x))
        print(
            "odom",
            od.std(),
            corr(od, x.mean(1)),
            "imu",
            np.array(
                [
                    corr(x.mean(1), np.interp(t, a["imu_t"], v))
                    for v in (*a["accel"].T, a["gyro_z"])
                ]
            ),
            "steer",
            np.array([corr(u, v) for u, v in zip(x.T, s.T)]),
        )
        if not leg:
            xp, yp = pos, x
        else:
            i = (pos >= xp.min()) & (pos <= xp.max())
            order = xp.argsort()
            print(
                "floor",
                np.array(
                    [
                        corr(v[i], np.interp(pos[i], xp[order], u[order]))
                        for u, v in zip(yp.T, x.T)
                    ]
                ),
            )
        if "tick_t" in a:
            q = inside(a["tick_t"])
            tt = a["tick_t"][q]
            z = a["tick_measured_rpm_milli"][q] * SIGN / 1000
            f, p, n = spectrum(tt, z)
            # Required equivalent current RMS for rigid lifted inertia alone.
            inertia = np.array(list(LIFTED.values())).reshape(3, 9)[:, 4]
            required = (
                2
                * np.pi
                * inertia
                * z.std(0)
                * np.sqrt((p[f >= 25] * f[f >= 25, None] ** 2).sum(0))
                / RATIO
            )
            print("required raw", required)
            print(
                "tick",
                len(tt),
                n,
                "command span",
                np.ptp(a["tick_rpm_milli"][q], 0),
                "peak",
                f[p.argmax(0)],
                "bands",
                fractions(f, p, [0, 25, 70, np.inf]),
            )
            # Reproduce the exact downsample, then remove everything above
            # the drive Nyquist before selecting those same frames.
            idx = np.searchsorted(tt, t - 1e-6)
            idx = np.minimum(idx, len(tt) - 1)
            match = (abs(tt[idx] - t) < 1e-6) & (abs(z[idx] - x).max(1) < 0.001)
            print("matched", match.sum())
            if n == len(tt):
                fft = np.fft.rfft(z, axis=0)
                fft[f >= len(t) / (2 * (t[-1] - t[0]))] = 0
                low = np.fft.irfft(fft, n=n, axis=0)[idx[match]]
                print("antialias", low.std(0), "odom r", corr(od[match], low.mean(1)))
                filtered = np.fft.irfft(fft, n=n, axis=0)
                velocity = filtered.mean(1)
                accel = np.gradient(velocity, tt)
                for key, signal in [
                    ("odom", a["odom_twist"][:, 0]),
                    ("imu", a["accel"][:, 0]),
                    ("imu", a["accel"][:, 1]),
                ]:
                    # Exploratory lag search. Compare accelerations to accelerations.
                    u = velocity if key == "odom" else accel
                    lags = np.arange(-100, 101, 5)
                    rs = np.array(
                        [
                            corr(u, np.interp(tt + lag / 1000, a[key + "_t"], signal))
                            for lag in lags
                        ]
                    )
                    best = np.argmax(abs(rs))
                    print("lag", key, lags[best], rs[best])
                if not leg:
                    low_out = low
                elif low_out is not None and match.all() and len(low_out) == len(xp):
                    print(
                        "floor low",
                        np.array(
                            [
                                corr(v[i], np.interp(pos[i], xp[order], u[order]))
                                for u, v in zip(low_out.T, low.T)
                            ]
                        ),
                    )
            train = rms is None
            if train:
                rms = fit(tt, z)
                print("RMS", rms)
            motor(a, inside, calibration, train)
        if "burst_current" in a:
            burst(a, leg)
        if rms is None:
            raise ValueError("provide 045244 first")
        trials = [summary(t, ripple(t - t[0], rms, seed)) for seed in range(20)]
        print(
            "seed passes",
            sum(
                all(
                    abs(u - v).max() <= limit
                    for u, v, limit in zip(summary(t, x), trial, [1, 0.2, 0.25])
                )
                for trial in trials
            ),
        )
        for label, time, obs in [("drive", t, x)] + (
            [("tick", tt, z)] if "tick_t" in a else []
        ):
            sim = ripple(time - time[0], rms)
            print(
                label,
                "sim",
                *summary(time, sim),
                "max errors",
                np.array(
                    [
                        abs(u - v).max()
                        for u, v in zip(summary(time, obs), summary(time, sim))
                    ]
                ),
            )
    return rms


# Include the canonical translation unit to call its private control() unchanged.
# No CAN, no floor. Lock steer, integrate the drive mode in lifted_axis.h units.
AXIS = r"""
#include "drive_v3_app.c"
void axis(int id, int delay, int window, const double *p, double threshold,
          const double *noise, double *out) {
    drive_app_t a;
    drive_init(&a, (drive_io_t){0}, id, 1);
    double w=0, current=0;
    for(int i=0;i<9000;i++) {
        double avg=0;
        for(int k=0;k<window;k++)
            if(i>delay+k) avg+=out[2*(i-delay-k-1)];
        int rpm=lround((avg/window+noise[i])*19/DSD_DRIVE_DRIVE_RATIO);
        drive_sample_t m={0,rpm,-rpm,true,true,true,{{0}}};
        if(i%5==0) {
            a.committed_ms=i+100;
            a.active.wheel_rpm_milli=i<500 ? 60*i : 30000;
            a.active.wheel_accel_rpm_milli_s=i<500 ? 60000 : 0;
        }
        control(&a,i+100,m);
        double u=.5*(a.output.motor1_current-a.output.motor2_current);
        current+=(u-current)/p[7];
        double free_w=w+.001*(current-p[5]*w)/p[4];
        double loss=.001*p[6]/p[4];
        w=(!w && fabs(current)<threshold) ? 0 :
            copysign(fmax(0,fabs(free_w)-loss),free_w);
        out[2*i]=w*DSD_DRIVE_DRIVE_RATIO;
        out[2*i+1]=rpm*DSD_DRIVE_DRIVE_RATIO/19;
    }
}
"""


def sweep(rms):
    params = ROOT / "simulation/isaac_sim/float_calibration/parameters.json"
    plant = json.loads(params.read_text())["axes"]["plant"]
    with tempfile.TemporaryDirectory() as d:
        so = Path(d) / "axis.so"
        subprocess.run(
            [
                "cc",
                "-O2",
                "-shared",
                "-fPIC",
                "-Ifirmware/canonical",
                "-Icentral_firmware/include",
                "-Ifirmware/include",
                "-x",
                "c",
                "-",
                "-x",
                "none",
                "tmp/host/libcanonical_drive.a",
                "-lm",
                "-o",
                str(so),
            ],
            cwd=ROOT,
            input=AXIS,
            text=True,
            check=True,
        )
        axis = ct.CDLL(str(so)).axis
        arr = np.ctypeslib.ndpointer(np.float64, flags="C")
        axis.argtypes = [ct.c_int] * 3 + [arr, ct.c_double, arr, arr]
        axis.restype = None
        t = np.arange(9000) * 0.001
        noise = ripple(t, rms)
        noise[:1000] = 0
        for j, p in enumerate(np.array(list(LIFTED.values())).reshape(3, 9)):
            for delay in [0, 5, 10, 20, 30, 35, 40, 45, 50]:
                for window in [1, 5, 20]:
                    for inject in (
                        [False, True] if delay == 0 and window == 1 else [False]
                    ):
                        y = np.empty((9000, 2))
                        axis(
                            j + 1,
                            delay,
                            window,
                            p,
                            plant[str(j + 1)]["static_friction"],
                            np.ascontiguousarray(noise[:, j] * inject),
                            y,
                        )
                        x = y[3000:]
                        f, power, _ = spectrum(t[3000:], x)
                        print(
                            "sil",
                            j + 1,
                            delay,
                            window,
                            int(inject),
                            x.mean(0),
                            x.std(0),
                            f[power.argmax(0)],
                            x[::20, 1].std(),
                        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--sweep", action="store_true")
    args = parser.parse_args()
    np.set_printoptions(precision=3, suppress=True)
    model = None
    calibration = {}
    for run in args.runs:
        model = analyze(run, model, calibration)
    if args.sweep:
        sweep(model)
