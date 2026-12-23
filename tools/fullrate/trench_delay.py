"""Offline command/odometry registration in central time. No USB receive timestamps."""

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

from tools.fullrate.brake_replay import read_chunks
from tools.fullrate.identify_response import (
    ODOMETRY,
    forward,
    link,
    load,
    predict,
    reference_at,
)

IDS = ["231608", "215255", "220140", "213856", "233056", "220807", "231832"]


def derivatives(state, chunks):
    data = chunks[int(state[-1])]
    _, _, start, count = link.CHUNK.unpack_from(data)
    elapsed = int(state[0]) - start
    for i in range(count):
        p = link.SEGMENT.unpack_from(data, link.CHUNK.size + i * link.SEGMENT.size)
        if 0 <= elapsed < p[0]:
            t = elapsed * 1e-6
            v, a, j = [complex(p[k], p[k + 4]) for k in (2, 3, 4)]
            return v + t * (a + t * j / 2), a + t * j
        elapsed -= p[0]
    raise ValueError("uncovered time")


def register(t, x, ts, target):
    """Joint integer delay and least-squares real gain for two body axes."""
    if not len(ts):
        raise ValueError("empty fitting interval")

    def score(ms):
        u = np.interp(ts - 1000 * ms, t, x)
        energy = np.vdot(u, u).real
        if not energy:
            raise ValueError("unexcited input")
        gain = np.vdot(u, target).real / energy
        return np.mean(abs(target - gain * u) ** 2) ** 0.5, ms, gain

    return min(map(score, range(-60, 201)))


def analyse(name, run, chunks):
    t, w, s, raw = run.time, run.wheels, run.states, run.raw
    cmd = forward(w[:, :, 3], w[:, :, 0], run.mask)
    wheel = forward(w[:, :, 7], w[:, :, 6], run.mask)
    model = json.loads(
        Path("output/sim-review/drive-response-20261222/model.json").read_text()
    )
    rpm, angle = (
        np.stack(
            [predict(p[key], w[:, i], axis) for i, p in enumerate(model["parameters"])],
            1,
        )
        for key, axis in (("rpm", 3), ("angle", 0))
    )
    pred = forward(rpm, angle, run.mask)
    omega = raw[:, 9] * ODOMETRY["imu_link"]["rotation_to_base"][2][2]
    sensor = (raw[:, 2] + raw[:, 3]) * 0.5 + 1j * (
        raw[:, 1] - ODOMETRY["j4"]["x_m"] * omega
    )
    ts = s[:, 0]
    if raw[0, 0] > ts[0] or raw[-1, 0] < ts[-1]:
        raise ValueError("missing odometry around RUN")
    age = (ts - raw[np.searchsorted(raw[:, 0], ts, side="right") - 1, 0]) / 1000
    odom = np.interp(ts, raw[:, 0], sensor)
    v, a = np.array([derivatives(x, chunks) for x in s]).T
    direction = np.exp(-1j * np.angle(v))
    err = (
        1000
        * (s[:, 1] + 1j * s[:, 2] - [reference_at(x, chunks) for x in s])
        * direction
    )
    tang = (a * direction).real
    active = abs(v) > 0.3
    flat = abs(tang) < 0.08
    turn = np.interp(ts, t, np.max(abs(w[:, :, 1]), axis=1)) > 20
    # Same instant in overlapping packets isolates revisions to the tracking frame.
    ends, shifts = [], []
    for i, j in zip(list(chunks), list(chunks)[1:]):
        stamp = link.CHUNK.unpack_from(chunks[j])[2]
        if stamp - link.CHUNK.unpack_from(chunks[i])[2] >= 60000:
            raise ValueError("nonoverlapping packets")
        ends.append(stamp)
        shifts.append(
            reference_at((stamp, j), chunks) - reference_at((stamp, i), chunks)
        )
    revision = np.r_[0j, np.cumsum(shifts)]
    frame = revision[np.searchsorted(ends, ts, "right")]
    change = (frame - revision[np.searchsorted(ends, ts - 500000, "right")]) * direction
    settled = active & (
        np.convolve((active & flat).astype(int), np.ones(51))[: len(ts)] == 51
    )
    row = {"id": name, "age50": np.median(age), "age95": np.percentile(age, 95)}
    if settled.any():
        row["frame500_mm"] = 1000 * np.median(change[settled].real)
        row["frame500_p95_mm"] = 1000 * np.percentile(abs(change[settled]), 95)
        wc = np.interp(ts, t, wheel)[settled]
        cc = np.interp(ts, t, cmd)[settled]
        row["wheel_cmd"] = np.vdot(cc, wc).real / np.vdot(cc, cc).real
        row["odom_wheel"] = np.vdot(wc, odom[settled]).real / np.vdot(wc, wc).real
    row["project_mm"] = (
        np.median(age[active] * abs(v[active]))
        if name in ("231608", "213856", "233056", "231832")
        else 0.0
    )
    row["yaw_span_deg"] = np.degrees(np.ptp(s[:, 3]))
    for label, mask in {
        "all": True,
        "straight": ~turn,
        "turn": turn,
        "up": tang > 0.08,
        "down": tang < -0.08,
        "flat": flat,
        "settled": settled,
        "east": flat & (v.real < -0.3),
        "west": flat & (v.real > 0.3),
    }.items():
        m = active & mask
        row[label + "_n"] = int(m.sum())
        row[label + "_mm"] = np.median(err.real[m]) if m.any() else None
        if label in ("all", "straight", "turn", "up", "down"):
            for key, x in (("cmd", cmd), ("model", pred), ("held", cmd)):
                if key != "cmd" and label != "all":
                    continue
                target = (
                    sensor[np.searchsorted(raw[:, 0], ts, "right") - 1]
                    if key == "held"
                    else odom
                )

                loss, lag, gain = register(t, x, ts[m], target[m])
                row.update(
                    {
                        label + key + "_ms": lag,
                        label + key + "_gain": gain,
                        label + key + "_rms": loss,
                    }
                )
    time = (ts - min(link.CHUNK.unpack_from(d)[2] for d in chunks.values())) / 1e6
    window = (
        active
        if name not in ("213856", "233056", "231832")
        else (time >= 11) & (time <= 12.5)
    )
    row.update(
        lo=err.real[window].min(),
        hi=err.real[window].max(),
        lateral=max(abs(err.imag[active])),
    )
    return {
        k: round(float(x), 5) if isinstance(x, np.floating) else x
        for k, x in row.items()
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    args = parser.parse_args()
    for name in IDS:
        (folder,) = args.logs.glob(f"trench_four_*_{name}_*")
        run = load(folder / "fullrate", require_motors=False)
        row = analyse(name, run, read_chunks(folder, run.epoch))
        if name == IDS[0]:
            writer = csv.DictWriter(sys.stdout, fieldnames=row, lineterminator="\n")
            writer.writeheader()
        writer.writerow(row)
