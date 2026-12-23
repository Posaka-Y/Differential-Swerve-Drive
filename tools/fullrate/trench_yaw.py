"""Offline angular budget, phase extrema and steering-dependent residual fit."""

import csv
import json
import sys
from pathlib import Path

import numpy as np
from scipy.integrate import cumulative_trapezoid
from scipy.ndimage import gaussian_filter1d

from tools.fullrate.brake_replay import read_chunks
from tools.fullrate.identify_response import (
    AZIMUTH_DEG,
    DRIVE,
    ODOMETRY,
    RPM_TO_MPS,
    forward,
    link,
    load,
    predict,
    reference_at,
    rms,
)
from tools.fullrate.trench_delay import derivatives, register

TRAIN = ("215255", "220140", "231608")
TEST = ("220807", "223157", "223812")


def heading(data):
    segments = [
        link.SEGMENT.unpack_from(data, link.CHUNK.size + i * link.SEGMENT.size)
        for i in range(link.CHUNK.unpack_from(data)[3])
    ]
    if not segments or any(x[9] != segments[0][9] or x[10] or x[11] for x in segments):
        raise ValueError("expected a fixed heading per packet")
    return segments[0][9]


def angular(rpm, angle, signs):
    # Each local zero is radial. Sum the three tangential speeds/radius.
    return (
        rpm
        * signs
        * RPM_TO_MPS
        * np.sin(np.radians(angle))
        / (3 * DRIVE["module_radius_m"])
    )


def analyse(name, run, chunks):
    s, raw, w = run.states, run.raw, run.wheels
    us = s[:, 0]
    t = (us - us[0]) * 1e-6
    ix = np.searchsorted(run.time, us)
    if not np.array_equal(run.time[ix], us):
        raise ValueError("unaligned state/tick")
    raw_t = raw[:, 0]
    if raw_t[0] > us[0] or raw_t[-1] < us[-1]:
        raise ValueError("raw coverage")
    omega = raw[:, 9] * ODOMETRY["imu_link"]["rotation_to_base"][2][2]
    g = np.interp(us, raw_t, omega)
    gyro = np.interp(us, raw_t, cumulative_trapezoid(omega, raw_t * 1e-6, initial=0))
    gyro = np.degrees(gyro - gyro[0])
    ref = np.unwrap([heading(chunks[int(x[-1])]) for x in s])
    e = np.degrees(np.angle(np.exp(1j * (s[:, 3] - ref))))
    frame = np.degrees(ref - ref[0])
    v, a = np.array([derivatives(x, chunks) for x in s]).T
    speed = abs(v)
    axis = np.exp(-1j * np.angle(v))
    along = (a * axis).real
    pos = s[:, 1] + 1j * s[:, 2]
    target = np.array([reference_at(x, chunks) for x in s])
    cross = 1000 * ((pos - target) * axis).imag
    active = speed > 0.3
    peak = np.argmax(abs(e))
    start = np.searchsorted(t, t[peak] - 1.005)
    win = slice(start, peak + 1)
    lat = np.argmax(abs(cross) * active)
    rate = abs(w[:, :, 1]).max(axis=1)
    signs = np.array([(-1) ** (run.mask >> j & 1) for j in range(3)])
    measured = w[ix]
    cmd = angular(measured[:, :, 3], measured[:, :, 0], signs)
    rpm_only = angular(measured[:, :, 7], measured[:, :, 0], signs)
    act = angular(measured[:, :, 7], measured[:, :, 6], signs)
    live = -3.5 * np.radians(e)
    row = {
        "id": name,
        "peak_s": t[peak],
        "peak": e[peak],
        "low": e.min(),
        "low_s": t[e.argmin()],
        "initial": e[0],
        "gyro": gyro[peak],
        "frame": frame[peak],
        "estimator": e[peak] - e[0] + frame[peak] - gyro[peak],
        "jump_mrad": 1000 * max(abs(np.diff(ref))),
        "raw_gap_ms": max(np.diff(raw_t[(raw_t >= us[0]) & (raw_t <= us[-1])])) * 0.001,
        "vx": v[peak].real,
        "vy": v[peak].imag,
        "accel": along[peak],
        "rate": rate[ix[peak]],
        "lat_mm": cross[lat],
        "lat_s": t[lat],
        "lat_yaw": e[lat],
        "steer2": measured[peak, 1, 6] % 360,
        "clip_ticks": sum(rate >= 539.99),
        "clip_window": sum(rate[ix[start] : ix[peak] + 1] >= 539.99),
        "p_max": max(abs(live)),
        "cmd_max": max(abs(cmd.sum(1))),
        "p_fk_rms": rms((cmd.sum(1) - live)[active]),
        "p_fk_peak": cmd[peak].sum() - live[peak],
        "gyro_1s": gyro[peak] - gyro[start],
        "frame_1s": frame[peak] - frame[start],
    }
    # Resolve the last half second in the final lateral axis, including
    # the starting error. Separate frame jumps at identical timestamps.
    left = np.searchsorted(t, t[lat] - 0.505)
    interval = slice(left, lat + 1)
    stamps = [link.CHUNK.unpack_from(data)[2] for data in chunks.values()]
    seq = list(chunks)
    shifts = sum(
        (
            reference_at((stamp, seq[j]), chunks)
            - reference_at((stamp, seq[j - 1]), chunks)
            for j, stamp in enumerate(stamps)
            if j and us[left] < stamp <= us[lat]
        ),
        0j,
    )
    body = s[:, 4] + 1j * s[:, 5]

    def integrate(value):
        return cumulative_trapezoid(value[interval], t[interval])[-1]

    delta = pos[lat] - pos[left]
    nominal = integrate(body * np.exp(1j * ref))
    actual = integrate(body * np.exp(1j * s[:, 3]))
    for label, value in {
        "initial": pos[left] - target[left],
        "yaw": actual - nominal,
        "tracking": nominal - (target[lat] - target[left] - shifts),
        "map": -shifts,
        "estimator": delta - actual,
    }.items():
        row["lat500_" + label] = 1000 * (value * axis[lat]).imag
    row["lat_clip_ticks"] = sum(rate[ix[left] : ix[lat] + 1] >= 539.99)
    # Compare against the opposite steering branch at similar body speed.
    same = (abs(s[:, 4]) < 0.18) & (s[:, 5] > 0.65) & (s[:, 5] < 1.05)
    for label, mask in (
        ("positive", same & (measured[:, 1, 7] > 0)),
        ("negative", same & (measured[:, 1, 7] < 0)),
    ):
        row[label + "_n"] = mask.sum()
        row[label + "_median"] = np.median(e[mask]) if mask.any() else np.nan
    # Sign change after traversing zero, including deliberate reverse departures.
    rev = np.zeros(len(s), bool)
    for j in range(3):
        moving = np.flatnonzero(abs(w[:, j, 3]) > 5)
        switches = moving[1:][np.diff(np.sign(w[moving, j, 3])) != 0]
        for k in switches:
            rev |= abs(us - run.time[k]) <= 200000
        m = run.motors[j]
        valid = (m[:, 1] >= run.seq[0]) & (m[:, 1] <= run.seq[-1])
        sat = (abs(m[:, 7:9]) >= 4000).any(axis=1)
        _, lag, gain = register(run.time, w[:, j, 3], run.time, w[:, j, 7])
        row.update(
            {
                f"lag{j + 1}": lag,
                f"gain{j + 1}": gain,
                f"p95_{j + 1}": np.percentile(abs(w[:, j, 6] - w[:, j, 0]), 95),
                f"sat{j + 1}": sum(sat & valid),
                f"sat_window{j + 1}": sum(
                    sat
                    & (m[:, 1] >= run.seq[ix[start]])
                    & (m[:, 1] <= run.seq[ix[peak]])
                ),
            }
        )
    for label, y in (("cmd", cmd), ("rpm", rpm_only - cmd), ("angle", act - rpm_only)):
        parts = np.degrees(cumulative_trapezoid(y[win], t[win], axis=0)[-1])
        row[label] = parts.sum()
        for j, part in enumerate(parts):
            row[label + str(j + 1)] = part
    row["residual"] = row["gyro_1s"] - row["cmd"] - row["rpm"] - row["angle"]
    rest = speed < 0.001
    entering = t[np.flatnonzero(np.diff(rest.astype(int)) == 1) + 1]
    after = ((t[:, None] >= entering) & (t[:, None] < entering + 0.5)).any(1)
    for label, mask in {
        "launch": t < 0.5,
        "acc": active & (along > 0.08),
        "brake": active & (along < -0.08),
        "flat": active & (abs(along) <= 0.08),
        "reverse": rev,
        "stop": after,
        "corner": active & (abs((a * axis).imag) > 0.2),
        "limited": rate[ix] >= 539.99,
    }.items():
        if mask.any():
            k = np.argmax(abs(e) * mask)
            row[label], row[label + "_s"] = e[k], t[k]
        else:
            row[label] = row[label + "_s"] = np.nan

    params = json.loads(
        Path("output/sim-review/drive-response-20261222/model.json").read_text()
    )["parameters"]
    rpm, angle = (
        np.stack([predict(p[key], w[:, j], col) for j, p in enumerate(params)], 1)[ix]
        for key, col in (("rpm", 3), ("angle", 0))
    )
    pred = angular(rpm, angle, signs).sum(1)
    q = forward(rpm, angle, run.mask)
    theta = np.radians(measured[:, 1, 6] + AZIMUTH_DEG[1])
    m = signs[1] * measured[:, 1, 7] * RPM_TO_MPS
    lateral = ((s[:, 4] + 1j * s[:, 5] - q) * np.exp(-1j * theta)).imag
    y = gaussian_filter1d(np.stack([g - act.sum(1), g - pred, lateral], 1), 6, axis=0)
    x = m[:, None] * np.stack(
        [
            np.ones(len(t)),
            np.cos(theta),
            np.cos(2 * theta),
            np.sin(theta),
            np.sin(2 * theta),
        ],
        1,
    )
    return row, x, y, np.stack([a.real, a.imag], 1)


def main(root):
    runs = []
    for name in TRAIN + TEST:
        (folder,) = root.glob(f"trench_four_smooth_*_{name}_*")
        run = load(folder / "fullrate")
        runs.append(analyse(name, run, read_chunks(folder, run.epoch)))
    _, x, y, accel = zip(*runs[: len(TRAIN)])
    coeff = np.linalg.lstsq(np.vstack(x), np.vstack(y), rcond=None)[0]
    accel_coeff = np.linalg.lstsq(np.vstack(accel), np.vstack(y)[:, 0], rcond=None)[0]
    print(coeff, accel_coeff, file=sys.stderr)
    for i, (row, x, y, accel) in enumerate(runs):
        row["wheel_accel_only"] = rms(y[:, 0] - accel @ accel_coeff)
        for j, key in enumerate(("wheel", "model", "lateral")):
            row[key + "_before"] = rms(y[:, j])
            row[key + "_after"] = rms((y - x @ coeff)[:, j])
        if not i:
            writer = csv.DictWriter(sys.stdout, fieldnames=row, lineterminator="\n")
            writer.writeheader()
        writer.writerow(
            {k: round(float(v), 5) if k != "id" else v for k, v in row.items()}
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
