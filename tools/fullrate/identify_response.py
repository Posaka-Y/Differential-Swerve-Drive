"""Identify R15/R5 command-to-feedback dynamics from fullrate captures, offline."""
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import struct

import numpy as np
from scipy.optimize import least_squares
from scipy.signal import lfilter

from tools.constants.drive_installation import AZIMUTH_DEG
from tools.constants.robot_constants import DRIVE, ODOMETRY
from tools.current_size import records
from tools.fullrate.decode import Stream
from tools.fullrate.trace import command
from tools.fullrate.usb_mcap import indexed
from tools.link import dsd_link as link

DT = .005
RPM_TO_MPS = np.pi*DRIVE["wheel_radius_m"]/30
ROTOR_RATIO = 3591/187


@dataclass
class Run:
    time: np.ndarray
    seq: np.ndarray
    wheels: np.ndarray  # local angle, rate, accel, rpm, rpm/s, applied, sensed angle, rpm
    mask: int
    states: np.ndarray
    raw: np.ndarray
    motors: list
    epoch: int


def load(folder, *, tail_us=0, require_motors=True):
    meta = json.loads((folder/"fullrate_capture.json").read_text())
    if (meta["central_tag"] not in ("eee8800c", "d8e81b2b", "165e5bc5", "d907aa09", "6c341bc2", "5d8efb4a", "7f64ec67", "9af64f34") or meta["mode"] != "full"
            or meta["error"] or meta["dropped_batches"] or not meta["binding"]):
        raise ValueError(f"invalid capture: {folder}")
    decoder = link.Decoder()
    ticks, states, raw = [], [], []
    motors = [Stream() for _ in range(3)]
    for _, data in indexed(folder):
        for packet in decoder.feed(data):
            for k, b in records(packet):
                if k == link.STATE_FAST:
                    states.append(link.LAYOUT[k].unpack(b))
                elif k == link.IMU_ODOM_RAW:
                    raw.append(link.LAYOUT[k].unpack(b))
                elif k == link.TRACE_CAN:
                    us, ident, n = struct.unpack_from("<QHB", b)
                    if ident >> 4 in (0x5e, 0x5f) and 1 <= ident % 16 <= 3:
                        if n != len(b)-11:
                            raise ValueError("trace length")
                        motors[ident % 16-1].accept(ident >= 0x5f0, b[11:], us)
                elif k in (link.TRACE_TICK, link.TRACE_SHORT):
                    c = command(k, b)
                    if not c:
                        continue
                    us, epoch, seq, mask, refs = c
                    full = k == link.TRACE_TICK
                    if epoch != meta["binding"][1] or struct.unpack_from("<I", b, 28 if full else 24)[0]:
                        raise ValueError("epoch change or trace loss")
                    row = [us, seq, mask]
                    for i, ref in enumerate(refs):
                        # v3_tick_trace_t includes measured steering rate; the short form omits it.
                        angle, rpm = struct.unpack_from("<i4xi" if full else "<ii", b,
                                                        92+48*i if full else 56+32*i)
                        row.extend((*ref, angle, rpm))
                    ticks.append(row)
    valid = [r["continuous"] and not r["not_enqueued"] for r in (m.result() for m in motors)]
    if decoder.drops or (require_motors and not all(valid)):
        raise ValueError("incomplete motor telemetry")
    if not ticks or not states or len(raw) < 2:
        raise ValueError("missing control or odometry records")
    a, s, raw = map(np.asarray, (ticks, states, raw))
    # Exclude the separate polarity probe and all powered stopping samples.
    moving = np.flatnonzero(s[:, 7] == 3)
    if not moving.size or np.any(np.diff(raw[:, 0]) <= 0):
        raise ValueError("no motion or unordered sensor data")
    s = s[np.split(moving, np.flatnonzero(np.diff(moving) != 1)+1)[-1]]
    a = a[(a[:, 0] >= s[0, 0]) & (a[:, 0] <= s[-1, 0]+tail_us)]
    if len(a) < 2 or len(np.unique(a[:, 2])) != 1:
        raise ValueError("polarity changed during RUN")
    if a[0, 0] != s[0, 0] or s[-1, 0] not in a[:, 0]:
        raise ValueError("missing boundary ticks")
    if (not np.all(np.diff(a[:, 1]) == 1) or np.any(np.abs(np.diff(a[:, 0])-5000) > 500)
            or np.any(np.diff(s[:, 0]) > 12000) or a[-1, 1] >= 65536):
        raise ValueError("expected a single continuous RUN without sequence wrap")
    w = a[:, 3:].reshape(-1, 3, 8).astype(float)
    w[:, :, [0, 1, 2, 3, 4, 6, 7]] *= .001
    if np.any(abs(w[:, :, 6:]) > 10000) or np.any(w[:, :, 5] >= a[:, 1, None]):
        raise ValueError("invalid angle, RPM or applied sequence")
    telemetry = [np.asarray(m.rows) if ok else None for m, ok in zip(motors, valid)]
    return Run(a[:, 0], a[:, 1], w, int(a[-1, 2]), s, raw, telemetry, epoch)


def lowpass(x, tau, delay):
    samples = delay/DT
    n = int(samples)
    frac = samples-n
    pole = np.exp(-DT/tau)
    kernel = np.r_[np.zeros(n), (1-pole)*np.array([1-frac, frac])]
    return lfilter(kernel, [1, -pole], x)


def predict(params, wheel, axis):
    """Unity DC gain. Reset the two filter states at every run boundary."""
    tau, delay, ff, second = params
    x = wheel[:, axis]
    y = lowpass(x-x[0]+ff*wheel[:, axis+1], tau, delay)
    if second:
        y = lowpass(y, second, 0.)
    return x[0]+y


def rms(x):
    return float(np.sqrt(np.mean(np.abs(x)**2)))


def fit(runs, unit, axis, order):
    target = 7 if axis == 3 else 6

    def parameters(p):
        return np.pad(p, (0, 4-order))

    def residual(p):
        return np.concatenate([predict(parameters(p), x[:, unit], axis)-x[:, unit, target] for x in runs])

    low, high = [.001, DT, 0., .001], [.4, .2, .25, .25]
    opt = least_squares(residual, [.12, .02, .07, .04][:order], bounds=(low[:order], high[:order]))
    if not opt.success:
        raise ValueError(opt.message)
    return parameters(opt.x).tolist()


def forward(rpm, angle, mask):
    signs = np.array([-1 if mask & (1 << i) else 1 for i in range(3)])
    return np.mean(rpm*signs*RPM_TO_MPS*np.exp(1j*np.radians(angle+AZIMUTH_DEG)), axis=1)


def motor_heads(run, unit):
    # Only the first row of each FR01 block carries an exact applied sequence.
    a = run.motors[unit]
    keep = ((a[:, 2] == 0) & (a[:, 5] == 1) & (a[:, 6] == 1)
            & (a[:, 1] >= run.seq[0]) & (a[:, 1] <= run.seq[-1]))
    heads = a[keep]
    idx = np.searchsorted(run.seq, heads[:, 1])
    if not np.array_equal(run.seq[idx], heads[:, 1]):
        raise ValueError("unmatched applied sequence")
    rpm = (heads[:, 11]-heads[:, 12])*DRIVE["drive_ratio"]/(2*ROTOR_RATIO)
    return idx, rpm


def motor_scores(run, unit, prediction):
    idx, rpm = motor_heads(run, unit)
    if not len(idx):
        raise ValueError("unmatched applied sequence")
    return dict(fresh_heads=len(idx), command_rpm=rms(run.wheels[idx, unit, 3]-rpm),
                predicted_rpm=rms(prediction[idx]-rpm))


def reference_at(state, chunks):
    """Evaluate the packet actually selected by Central, not the latest sent."""
    data = chunks[int(state[-1])]
    _, _, start, count = link.CHUNK.unpack_from(data)
    elapsed = int(state[0])-start
    for i in range(count):
        segment = link.SEGMENT.unpack_from(data, link.CHUNK.size+i*link.SEGMENT.size)
        if 0 <= elapsed < segment[0]:
            t = elapsed*1e-6
            def position(j):
                x, v, a, jerk = segment[j:j+4]
                return x+t*(v+t*(a/2+t*jerk/6))
            return complex(position(1), position(5))
        elapsed -= segment[0]
    raise ValueError("applied chunk does not cover sample time")


def score(run, params, chunks):
    w = run.wheels
    units, rpm, angle = [], [], []
    for i, p in enumerate(params):
        y = predict(p["rpm"], w[:, i], 3)
        a = predict(p["angle"], w[:, i], 0)
        rpm.append(y)
        angle.append(a)
        units.append(dict(command_rpm=rms(w[:, i, 3]-w[:, i, 7]), predicted_rpm=rms(y-w[:, i, 7]),
                          command_deg=rms(w[:, i, 0]-w[:, i, 6]), predicted_deg=rms(a-w[:, i, 6]),
                          rotor=motor_scores(run, i, y)))
    measured = forward(w[:, :, 7], w[:, :, 6], run.mask)
    cmd = forward(w[:, :, 3], w[:, :, 0], run.mask)
    pred = forward(np.asarray(rpm).T, np.asarray(angle).T, run.mask)
    s, t = run.states, run.time
    tail = t >= t[-1]-1_200_000
    # A local displacement check with recorded heading, never used as model input.
    rot = np.exp(1j*np.interp(t, s[:, 0], np.unwrap(s[:, 3])))
    raw = run.raw
    sensor_time = raw[:, 0]
    if (sensor_time[0] > t[0] or sensor_time[-1] < t[-1]
            or np.any(np.diff(sensor_time[(sensor_time >= t[0]) & (sensor_time <= t[-1])]) > 15000)):
        raise ValueError("missing odometry in verification interval")
    omega = raw[:, 9]*ODOMETRY["imu_link"]["rotation_to_base"][2][2]
    odom = np.interp(t, sensor_time, (raw[:, 2]+raw[:, 3])*.5 + 1j*(raw[:, 1]-ODOMETRY["j4"]["x_m"]*omega))
    ref = reference_at(s[-1], chunks)
    origin = s[np.searchsorted(s[:, 0], t[-1]-1_200_000)]
    interval = t >= origin[0]
    age = origin[0]-raw[np.searchsorted(raw[:, 0], origin[0], side="right")-1, 0]
    if not 0 <= age <= 10500 or raw[-1, 0] < t[-1]:
        raise ValueError("missing odometry around braking window")
    start = complex(*origin[1:3])+complex(*origin[4:6])*np.exp(1j*origin[3])*age*1e-6

    def displacement(v):
        vel = (rot*v)[interval]
        return np.sum((vel[:-1]+vel[1:])*.5*np.diff(t[interval])*1e-6)

    body = {}
    for name, v in (("command", cmd), ("model", pred), ("wheel", measured)):
        body[name] = dict(wheel_rmse_mps=rms(v-measured), odom_rmse_mps=rms(v-odom),
                          last_wheel_rmse_mps=rms((v-measured)[tail]),
                          last_odom_rmse_mps=rms((v-odom)[tail]),
                          final_ref_error_mm=abs(start+displacement(v)-ref)*1000,
                          last_displacement_error_mm=abs(displacement(v)-displacement(odom))*1000)
    return dict(samples=len(t), units=units, body=body,
                window_s=(t[-1]-origin[0])*1e-6,
                recorded_final_ref_error_mm=abs(complex(*s[-1, 1:3])-ref)*1000,
                integrated_odom_final_ref_error_mm=abs(start+displacement(odom)-ref)*1000)


def identify(runs, holdout, chunks):
    # Last development run is the model-selection fold. Refit with it only
    # after choosing model order. Holdout never participates in either step.
    train = [r.wheels for r in runs]
    params, validation = [], []
    for i in range(3):
        p, metrics = {}, {}
        for name, axis, target in (("rpm", 3, 7), ("angle", 0, 6)):
            x = train[-1][:, i]
            errors = {}
            for order in (2, 3, 4):
                candidate = fit(train[:-1], i, axis, order)
                errors[order] = rms(predict(candidate, x, axis)-x[:, target])
            # Prefer the simpler model within one percent of minimum validation RMSE.
            chosen = min(k for k in errors if errors[k] <= min(errors.values())*1.01)
            p[name] = fit(train, i, axis, chosen)
            metrics[name] = dict(order=chosen, rmse=errors)
        params.append(p)
        validation.append(metrics)
    return dict(period_s=DT, parameters=params, validation=validation, holdout=score(holdout, params, chunks))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    args = parser.parse_args()
    ids = ["192819", "201834", "202408", "204604", "205029"]
    runs = []
    for ident in ids:
        path, = args.logs.glob(f"trench_four_*_20261222_{ident}/fullrate")
        runs.append(load(path))
    from tools.fullrate.brake_replay import read_chunks
    result = identify(runs[:-1], runs[-1], read_chunks(path.parent, runs[-1].epoch))
    result.update(tick_counts={k: len(r.time) for k, r in zip(ids, runs)}, train=ids[:-2], selection=ids[-2], test=ids[-1])
    print(json.dumps(result, indent=2, allow_nan=False))
