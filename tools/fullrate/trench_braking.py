"""Offline sensitivity analysis for the inset-home R15 four-trench run."""

import argparse
import csv
import math
from pathlib import Path

import numpy as np

from tools.fullrate.brake_replay import read_chunks
from tools.fullrate.identify_response import load, reference_at
from tools.fullrate.step3_control import FIELDS, TICK, TrenchFourSmooth, run
from tools.link import dsd_link as link


def candidate(team, speed, brake, accel=1.30):
    if speed == 1.5:
        return TrenchFourSmooth(speed, team, field_margin=True)
    if speed != 2.0 or not 0.4 <= brake <= 0.95 or not 0.75 <= accel <= 1.30:
        raise ValueError("invalid offline envelope")

    class Leg(TrenchFourSmooth.leg_type):
        high_speed_brake_max = brake
        high_speed_tan_max = accel

    class Plan(TrenchFourSmooth):
        leg_type = Leg

    return Plan(speed, team, field_margin=True)


def recorded(folder):
    capture = load(folder / "fullrate")
    chunks = read_chunks(folder, capture.epoch)
    start = link.CHUNK.unpack_from(chunks[1])[2] + 20000
    rows = []
    for row in capture.states:
        if not row[-1]:
            continue
        ref = reference_at(row, chunks)
        yaw = link.SEGMENT.unpack_from(chunks[row[-1]], link.CHUNK.size)[9]
        # Constant westward heading. Transform signed errors to field axes.
        e = (complex(*row[1:3]) - ref) * np.exp(1j * (math.pi - yaw))
        angle = math.remainder(row[3] - yaw, math.tau)
        rows.append(
            ((row[0] - start) * 1e-6, e.real, e.imag, angle, math.hypot(*row[4:6]))
        )
    a = np.asarray(rows)
    if np.max(np.diff(a[:, 0])) > 0.015 or a[-1, 0] < 52:
        raise ValueError("expected complete 231832 trajectory")
    return a


def progress(ref):
    # Match positions by travel within each leg. Break ties at holds using time.
    distance = np.r_[
        0.0, np.cumsum(np.linalg.norm(np.diff(ref[:, :2], axis=0), axis=1))
    ]
    return distance + np.arange(len(ref)) * TICK * 0.001


def interpolate(t, ts, data):
    return np.column_stack([np.interp(t, ts, v) for v in data.T])


def residual(log, plan, refs, path):
    t = np.arange(len(path)) * TICK
    obs = interpolate(t, log[:, 0], log[:, 1:4])
    return plan, refs, obs - (path[:, :3] - refs[:, :3])


def transfer(source, plan, refs, path):
    """Carry the observed 1.5 m/s discrepancy to the same part of each new leg.

    A stress indicator, not a prediction of the actual closed-loop trajectory.
    """
    old, old_ref, delta = source
    e = path[:, :3] - refs[:, :3]
    t = np.arange(len(path)) * TICK
    for j, start in enumerate(plan.starts):
        old_start = old.starts[j]
        move = (t >= start) & (t < start + plan.travel[j])
        old_t = np.arange(len(old_ref)) * TICK
        old_move = (old_t >= old_start) & (old_t < old_start + old.travel[j])
        if np.any(move):
            q = progress(refs[move])
            r = progress(old_ref[old_move])
            e[move] += interpolate(q, r, delta[old_move])
        hold = (t >= start + plan.travel[j]) & (t < start + plan.travel[j] + 1.0)
        e[hold] += interpolate(
            t[hold] - start - plan.travel[j] + old_start + old.travel[j], old_t, delta
        )
    return e


def trial(plan, team, speed, field, seed, contact, brake, source=None):
    details = {}

    def observe(ref, path, trace):
        t = np.arange(len(trace)) * TICK
        details.update(
            reached_ref_mps=np.linalg.norm(ref[:, 3:5], axis=1).max(),
            body_peak_mps=np.linalg.norm(path[:, 3:5], axis=1).max(),
            guard_peak_s=t[trace[:, 1].argmax()],
        )
        if source is not None:
            err = transfer(source, plan, ref, path)
            pos = np.linalg.norm(err[:, :2], axis=1) * 1000
            angle = np.abs(np.degrees(err[:, 2]))
            details.update(
                stress_mm=pos.max(),
                stress_pos_s=t[pos.argmax()],
                stress_deg=angle.max(),
                stress_yaw_s=t[angle.argmax()],
            )

    stats = run(
        team, speed, field, "A", 0, contact, seed, True, plan=plan, observe=observe
    )
    return dict(**stats, brake=brake, plan_s=plan.duration, **details)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--repeat",
        action="store_true",
        help="check finalists with new sensor noise seeds",
    )
    args = parser.parse_args()
    log = recorded(args.trial)
    base = candidate("blue", 1.5, 0.78)
    saved = []

    def capture(ref, path, trace):
        saved.append(residual(log, base, ref, path))

    result = run(
        "blue", 1.5, "nominal", "A", 0, field_margin=True, plan=base, observe=capture
    )
    if result["result"] != "complete":
        raise ValueError("incomplete reference model")
    conditions = [(1.5, 0.78, 1.05)] + [
        (2.0, b, 1.30)
        for b in (0.95, 0.9, 0.85, 0.8, 0.78, 0.75, 0.7, 0.65, 0.6, 0.55, 0.5, 0.45)
    ]
    conditions.extend(
        (2.0, b, a) for b in (0.78, 0.70, 0.65, 0.60) for a in (1.15, 1.05, 0.95)
    )
    if args.repeat:
        conditions = [
            (1.5, 0.78, 1.05),
            (2.0, 0.70, 1.05),
            (2.0, 0.65, 0.95),
            (2.0, 0.60, 0.95),
        ]
    with args.output.open("w") as f:
        writer = None
        for speed, brake, accel in conditions:
            for team in ("blue", "red"):
                plan = candidate(team, speed, brake, accel)
                cases = [(field, 17, "contact") for field in FIELDS]
                if team == "blue":
                    cases.extend(
                        [
                            ("nominal", 18, "contact"),
                            ("nominal", 19, "contact"),
                            ("nominal", 17, "weak-braking"),
                        ]
                    )
                if args.repeat:
                    if team != "blue":
                        continue
                    cases = [("nominal", seed, "contact") for seed in range(20, 40)]
                for field, seed, contact in cases:
                    src = saved[0] if team == "blue" and contact == "contact" else None
                    r = trial(plan, team, speed, field, seed, contact, brake, src)
                    r["accel"] = accel
                    if writer is None:
                        writer = csv.DictWriter(f, list(r), lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(r)
                f.flush()


if __name__ == "__main__":
    main()
