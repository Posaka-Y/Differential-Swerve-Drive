"""Offline analysis for the two 045244 starts. Times in ms unless specified."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

from simulation.isaac_sim.drive import DRIVE_RATIO, GEAR_EFFICIENCY, TORQUE_PER_RAW
from tools import trace_v3 as trace

NM = 2 * TORQUE_PER_RAW * GEAR_EFFICIENCY / DRIVE_RATIO


def read(path):
    from mcap.reader import make_reader
    from mcap_ros2.decoder import DecoderFactory

    rx = trace.link.Decoder()
    rows = defaultdict(list)
    with path.open("rb") as f:
        reader = make_reader(f, decoder_factories=[DecoderFactory()])
        for _, channel, _, msg in reader.iter_decoded_messages(
            topics=["/trial/usb", "/trial/sample"]
        ):
            if channel.topic == "/trial/sample":
                rows["trial"].append(json.loads(msg.data))
                continue
            for direction, _, raw in json.loads(msg.data):
                if direction == "rx":
                    for outer in rx.feed(bytes.fromhex(raw)):
                        for packet in trace.unpack_group(outer):
                            row = trace.decode(packet)
                            if row:
                                rows[row["kind"]].append(row)
    return rows


def response(u, delay, tau):
    a = np.exp(-1 / tau)
    return lfilter([1 - a], [1, -a], np.r_[np.zeros(delay), u][: len(u)])


def estimate(u, y, model=None):
    # Exclude filter transients after missing inputs. No interpolation of replies.
    bad = np.convolve(~np.isfinite(u), np.ones(50))[: len(u)] > 0
    valid = np.isfinite(y) & ~bad & (np.arange(len(u)) >= 50)
    u = np.nan_to_num(u)
    if model is None:

        def fit(d, tau):
            x = response(u, d, tau)[valid]
            gain = x @ y[valid] / (x @ x)
            return np.mean((x * gain - y[valid]) ** 2), (d, tau, gain)

        model = min(fit(d, t) for d in range(16) for t in np.arange(0.25, 20.25, 0.25))[
            1
        ]
    d, tau, gain = model

    def rms(x):
        return np.sqrt(np.mean((x[valid] - y[valid]) ** 2))

    return model, rms(response(u, d, tau) * gain), rms(u), valid.sum()


def sync(blocks, clock):
    offsets = [
        clock[b["first_applied16"]] - b["first_ms"]
        for b in blocks
        if b["first_applied16"] in clock
    ]
    return np.median(offsets), np.ptp(offsets)


def harmonic(y, angle):
    x = np.column_stack([np.sin(angle), np.cos(angle), np.ones(len(y))])
    return 1 - np.var(y - x @ np.linalg.lstsq(x, y, rcond=None)[0]) / np.var(y)


def columns(rows, names):
    return np.array([[x[k] for k in names.split()] for x in rows], float).T


def report(label, *data):
    print(label, np.round(data, 3).tolist())


def analyze(rows):
    source = Path(__file__).parents[1] / "isaac_sim/float_calibration/parameters.json"
    plant = json.loads(source.read_text())["axes"]["plant"]
    ticks = rows["tick"]
    us, seq = columns(ticks, "us command")
    units = [[x["units"][i] for x in ticks] for i in range(3)]
    cmd = columns(units[0], "rpm_milli")[0] / 1000
    edges = np.flatnonzero(np.diff((cmd != 0).astype(int))) + 1
    starts = edges.reshape(2, 2)
    models = []
    threshold = None
    for leg, (start, stop) in enumerate(starts):
        t = (us - us[start]) / 1000
        clock = {int(k) % 65536: v for k, v in zip(seq, t) if abs(v) < 1100}
        et, *counts = columns(rows["encoder"], "us j4 j5 j6")
        et = (et - us[start]) / 1000
        change = np.any(np.diff(counts, axis=1) != 0, axis=0)
        body = et[1:][change & (et[1:] >= 0)][0]
        it, v5, v6, ax, ay, gz = columns(rows["imu_odom"], "us j5_mps j6_mps ax ay gz")
        it = (it - us[start]) / 1000
        v = (v5 + v6) / 2
        onset = it[(it >= 0) & (abs(v) > 0.005)][0]
        report(
            "body, odom>5mm/s, full, zero",
            body,
            it[(it >= 0) & (abs(v) > 0.005)][0],
            t[(t >= 0) & (abs(cmd) >= 29.99)][0],
            t[stop],
        )
        rpm = np.array([columns(u, "measured_rpm_milli")[0] / 1000 for u in units])
        peak = np.argmax(np.where((t >= 0) & (t < body), abs(rpm).max(axis=0), -1))
        report("peak", t[peak], *rpm[:, peak])
        later = np.argmax(np.where((t >= 0) & (t < onset), abs(rpm).max(axis=0), -1))
        report("v at peak", np.interp(t[later], it, v))
        report("peak before 5mm/s", t[later], *rpm[:, later])
        report(
            "all >5 directed",
            t[
                (t >= 0)
                & np.all(
                    rpm * np.array([[1], [-1], [-1]]) * np.sign(cmd[start]) >= 5, axis=0
                )
            ][0],
        )
        for a in (ax, ay, gz):
            report(
                "imu baseline, peak±20, later±20, pre-motion range",
                np.mean(a[(it < 0) & (it > -200)]),
                np.mean(a[abs(it - t[peak]) <= 20]),
                np.mean(a[abs(it - t[later]) <= 20]),
                np.ptp(a[(it >= 0) & (it < body)]),
            )
        st = it - t[stop]

        moving = st[(st >= 0) & (st < 800) & (abs(v) > 0.002)]
        end = moving[-1] if len(moving) else 0
        report(
            "stop v0,last moving, mean accel",
            np.interp(0, st, v),
            end,
            -np.interp(0, st, v) * 1000 / max(end, 1),
        )
        total = []
        grid = np.arange(0, 751)
        for i, u in enumerate(units):
            print("leg/unit", leg, i + 1)
            blocks = sorted(
                [
                    b
                    for b in rows["current_burst"]
                    if b["unit"] == i + 1 and b["first_applied16"] in clock
                ],
                key=lambda b: b["first_ms"],
            )
            offset, spread = sync(blocks, clock)
            report(
                "max offset residual",
                max(
                    abs(clock[b["first_applied16"]] - b["first_ms"] - offset)
                    for b in blocks
                ),
            )
            samples = [s for b in blocks for s in b["samples"]]
            ms, c1, c2, f1, f2 = columns(
                samples, "ms command1 command2 feedback1 feedback2"
            )
            assert len(blocks) == 181 and np.all(np.diff(ms) == 1)
            bt = ms + offset
            report(
                "sync span, trigger",
                spread,
                next(b["first_ms"] + offset for b in blocks if b["trigger"]),
            )
            for j, (c, f) in enumerate([(c1, f1), (c2, f2)]):
                model, err, base, n = estimate(c, f, models[2 * i + j] if leg else None)
                if not leg:
                    models.append(model)
                vals = f[np.isfinite(f)]
                report(
                    "period median,max,gcd,common lag unity RMSE",
                    np.median(np.diff(ms[np.isfinite(f)])),
                    np.max(np.diff(ms[np.isfinite(f)])),
                    np.gcd.reduce(np.diff(vals.astype(int))),
                    estimate(c, f, (0, np.median([m[1] for m in models]), 1))[1]
                    if leg
                    else np.nan,
                )
                delta, freq = np.unique(abs(np.diff(f)), return_counts=True)
                report(
                    "fit d,tau,g,rmse,direct,n,valid,levels,mode,repeat",
                    *model,
                    err,
                    base,
                    n,
                    len(vals),
                    len(np.unique(vals)),
                    delta[freq.argmax()],
                    np.mean(np.diff(f) == 0),
                )
            drive = (f1 - f2) / 2
            steer = (f1 + f2) / 2
            sign = np.sign(cmd[start]) * (1 if i == 0 else -1)

            def avg(x, event, bt=bt):
                return np.nanmean(x[(bt >= event - 20) & (bt < event)])

            total.append([sign * avg(drive, g) for g in grid])
            wheel = t[(t >= 0) & (abs(rpm[i]) >= 5)][0]
            angle = np.unwrap(columns(u, "steer_mdeg")[0] / 1000, period=360)
            report(
                "pre steer range, peak delta",
                np.ptp(angle[(t >= 0) & (t < body)]),
                angle[peak] - angle[start],
                angle[later] - angle[start],
                np.ptp(angle[abs(t - t[later]) < 20]),
            )
            motor = [
                m for m in rows["motor"] if m["unit"] == i + 1 and m["feedback_valid"]
            ]
            mt, p, integral, ff, a, b, r1, r2, y, z = columns(
                motor,
                "us drive_p drive_i drive_accel_ff angle1 angle2 rpm1 rpm2 feedback1 feedback2",
            )
            mt = (mt - us[start]) / 1000
            static = plant[str(i + 1)]["static_friction"]
            report(
                "float Nm, excess N wheel, body, 5mm/s",
                static * NM,
                *[
                    (sign * avg(drive, e) - static) * NM / 0.0325
                    for e in (wheel, body, onset)
                ],
            )
            for event in [wheel, t[peak], body, onset, t[later]]:
                idx = np.argmin(abs(mt - event))
                report(
                    "event ms,S,D,F,cmdD,PI time,P,I,FF",
                    event,
                    avg(steer, event),
                    avg(drive, event),
                    avg(drive, event) * NM / 0.0325,
                    avg((c1 - c2) / 2, event),
                    mt[idx],
                    p[idx],
                    integral[idx],
                    ff[idx],
                )
            steady = (mt > 1000) & (mt < t[stop] - 1000)
            speed = (r1 - r2) * DRIVE_RATIO / (2 * (3591 / 187))
            w = speed[steady]
            current = (y - z) / 2
            report(
                "steady n,mean,sd,R2 angles,7x,current corr,command P corr",
                len(w),
                w.mean(),
                w.std(),
                *[
                    harmonic(w, h * ang[steady] * np.pi / 4096)
                    for h in (1, 7)
                    for ang in (a, b)
                ],
                np.corrcoef(w, current[steady])[0, 1],
                np.corrcoef(w, p[steady])[0, 1],
            )
            for lo, hi in [(0, end), (300, 500)]:
                segment = current[(mt >= t[stop] + lo) & (mt < t[stop] + hi)]
                report(
                    "stop n,D", len(segment), segment.mean() if len(segment) else np.nan
                )
            report(
                "pre onset I range, steer range",
                *np.percentile(integral[(mt >= 0) & (mt < onset)], [0, 100]),
                np.ptp(angle[(t >= 0) & (t < onset)]),
            )
        summed = np.sum(total, axis=0)
        if not leg:
            secondary = np.interp(onset, grid, summed)
            threshold = np.interp(body, grid, summed)
        report(
            "5mm/s threshold,actual,first",
            secondary,
            np.interp(onset, grid, summed),
            next(iter(grid[summed >= secondary]), np.nan),
        )
        hits = grid[summed >= threshold]
        report(
            "threshold,actual,first,max",
            threshold,
            np.interp(body, grid, summed),
            hits[0] if len(hits) else np.nan,
            summed.max(),
        )
    return models


def compare(samples):
    for phase in ("out", "back"):
        leg = [
            x
            for x in samples
            if x["phase"] == phase and x["vx"] != 0 and x.get("odometry")
        ]
        t0 = leg[0]["t"]
        event = next(x for x in leg if abs(x["odometry"][4]) > 0.005)
        report(
            phase + " host 5mm/s, peak",
            1000 * (event["t"] - t0),
            max(abs(v) for x in leg if x["t"] < event["t"] for v in x["drive"][4:7]),
        )


def parameters(models):
    # field_lab uses alpha=1/(1+lag_ms) at 1 kHz.
    lag = [1 / np.expm1(1 / tau) for _, tau, _ in models]
    entries = {
        "lag_ms": {
            "value": float(np.median(lag)),
            "lo": 0,
            "hi": 12,
            "unit": "ms",
            "status": "fitted",
            "evidence": "045244 outbound command to reply; envelope includes float effective lag",
        },
        "delay_ms": {
            "value": None,
            "lo": None,
            "hi": None,
            "unit": "ms",
            "status": "unidentifiable",
            "evidence": "central command delay is distinct from current reply delay",
        },
    }
    for i in range(1, 4):
        for name in ("drive_static_nm", "drive_kinetic_nm", "steer_static_nm"):
            entries[name + str(i)] = {
                "value": None,
                "lo": 0,
                "hi": None,
                "unit": "N m",
                "status": "unidentifiable",
                "evidence": "coupled axles, unknown contact force and inertia",
            }
    return {"model": "current_burst_observation", "parameters": entries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bag", type=Path)
    parser.add_argument("-o", type=Path, required=True)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    rows = read(args.bag)
    result = parameters(analyze(rows))
    compare(rows["trial"])
    if args.previous:
        compare(read(args.previous)["trial"])
    args.o.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
