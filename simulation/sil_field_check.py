"""Offline Dec 13 only. Use python -m simulation.sil_field_check ROOT SIL."""
import io
import json
import subprocess
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt
from scipy.stats import spearmanr

from tools.runlog.analysis import read

TRAIN = ("01-right", "03-back", "02-left-arc-out", "02-right-arc-out", "s300b", "s450c")
TEST = ("04-front", "s600", "fig1", "fig2", "fig3", "cross17", "cross20")
BAND = butter(3, (3, 15), fs=50, btype="bandpass", output="sos")


def rms(a):
    return np.sqrt(np.mean(abs(a)**2))


def recording(root, name):
    field = root / ".local/sim-real-lab/20261213-field"
    index = json.loads((field / "index.json").read_text())
    (folder,) = [field/r["directory"] for r in index["recordings"] if Path(r["directory"]).name == name]
    if name not in TRAIN + TEST or not folder.resolve().is_relative_to(field.resolve()):
        raise ValueError("expected a Dec 13 development recording")
    _, start, events, channels = read(folder)
    zero = next(t for t, _ in channels["commit"] if t >= start)
    stop = next(e["t"] for e in events if e["event"] == "float_step" and e["index"] == 2)
    ticks = np.arange(0, (stop-zero)*1000, 20, dtype=int)
    path = root / "tmp/straight-f405-lab-20261214-night/batches/inputs"
    with np.load(path/f"{name}.npz") as data:
        # field_night.prepare_inputs stored 1.5 s of pre-roll and 2.95 s of rest.
        cmd, initial = data["cmd"], data["initial"]
    clock = np.rint([1000*(t-zero) for t, _ in channels["commit"] if zero <= t <= stop+2.95])
    if not np.array_equal(clock, np.load(path/f"{name}-ticks.npy")):
        raise ValueError("COMMIT clock mismatch")
    if abs(len(cmd)-1-4450-(stop-zero)*1000) > 1:
        raise ValueError("duration mismatch")

    def resample(key, fields):
        rows = [(t-zero, *[v[k] for k in fields]) for t, v in channels[key]
                if -.1 <= t-zero <= stop-zero+.1 and
                (key == "odom_pose" or (v["validity"] == 31 and not v["errors"]))]
        # ODOM frames can share one host receive timestamp. Keep the latest frame.
        if key == "odom_pose":
            rows = [row for row, nxt in zip(rows, rows[1:]) if row[0] != nxt[0]] + rows[-1:]
        t, *values = np.array(rows).T
        if t[0] > 0 or t[-1] < ticks[-1]/1000 or np.max(np.diff(t)) > .06 or np.min(np.diff(t)) <= 0:
            raise ValueError(f"coverage {name} {key}")
        values[0] = np.unwrap(values[0], period=360)
        return np.array([np.interp(ticks/1000, t, v) for v in values]).T

    real = np.stack([resample(f"u{i}_state", ("steer_deg", "wheel_rpm")) for i in (1, 2, 3)], axis=1)
    _, vx, vy = resample("odom_pose", ("yaw_deg", "vx_mps", "vy_mps")).T
    # Dec 13 conventions, see field_alignment.audit_axes. ODOM is not ground truth.
    v = real[:, :, 1] * [1, -1, -1] * np.pi*.0325/30
    fk = (v*np.exp(1j*np.deg2rad(real[:, :, 0]-[-60, 60, 0]))).mean(axis=1)
    odom = vx + 1j*vy
    buf = io.StringIO()
    np.savetxt(buf, initial.reshape(1, 6))
    np.savetxt(buf, cmd[:ticks[-1]+1501].reshape(-1, 12), fmt="%.9g")
    return buf.getvalue(), real, cmd[1500+ticks][:, :, [0, 3]], rms(fk-odom)


def error(a, b):
    e = a-b
    e[:, :, 0] = (e[:, :, 0]+180) % 360-180
    return e


def metrics(sil, sample, factor):
    data, real, target, slip = sample
    raw = subprocess.check_output([sil, "--replay"], input=f"{factor}\n"+data, text=True)
    sim = np.loadtxt(io.StringIO(raw)).reshape(-1, 3, 2)[75:]
    if sim.shape != real.shape or not np.isfinite(sim).all():
        raise ValueError("invalid replay")
    out = {"fk_odom_mps": slip}
    for j, key in enumerate(("angle", "rpm")):
        a, b = [error(q, target)[:, :, j] for q in (sim, real)]
        x, y = [sosfiltfilt(BAND, e, axis=0) for e in (a, b)]
        out[key] = [rms(error(sim, real)[:, :, j]), rms(a), rms(b), rms(x)/rms(y),
                    np.corrcoef(a.ravel(), b.ravel())[0, 1], rms(x), rms(y)]
    return out


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("sil", type=Path)
    args = parser.parse_args()
    train = [recording(args.root, name) for name in TRAIN]
    losses = {k: np.mean([metrics(args.sil, s, k)["rpm"][0] for s in train]) for k in (1, 1.5, 2, 3, 4)}
    best = min(losses, key=losses.get)
    print("train", losses)
    test = [recording(args.root, name) for name in TEST]
    for k in dict.fromkeys([1, best]):
        rows = [metrics(args.sil, s, k) for s in test]
        print(k, json.dumps(dict(zip(TEST, rows)), allow_nan=False))
        for key in ("angle", "rpm"):
            rmse, sim, real, ratio, corr, *_ = np.array([r[key] for r in rows]).T
            rev = np.sum(np.subtract.outer(sim, sim)*np.subtract.outer(real, real) < 0)//2
            print(key, "med/std/max", np.median(rmse), rmse.std(), rmse.max(),
                  "r/rho/inversions", np.corrcoef(sim, real)[0, 1], spearmanr(sim, real).statistic, rev,
                  "band/corr", np.median(ratio), np.median(corr))


if __name__ == "__main__":
    main()
