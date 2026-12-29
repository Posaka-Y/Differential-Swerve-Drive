"""Host-only counterexamples for candidate D."""
import json
import tempfile
from pathlib import Path

import numpy as np

from simulation.drive_hold.compare import build, repeated
from simulation.stop_hold import compare as stop

CASES = ("075512-1-2", "075512-1-4", "061605-2-2", "065121-3-1")
SOURCE = stop.ROOT / "output/sim-review/stop-sil-20261220"
VARIANTS = {name: stop.VARIANTS[name] for name in ("A", "D")}


def load_metrics(trace):
    active = trace[:, 8].astype(bool)
    starts = np.flatnonzero(active & ~np.r_[False, active[:-1]])
    ends = np.flatnonzero(~active & np.r_[False, active[:-1]])
    angle_exits = ends[abs(trace[ends, 12]) > .5]
    return {
        **stop.metrics(trace),
        "end_angle_deg": float(trace[-1, 1]),
        "active_at_299": bool(active[299]),
        "activation_ms": starts.tolist(),
        "release_ms": ends.tolist(),
        "angle_release_ms": angle_exits.tolist(),
        "reactivation_intervals_ms": np.diff(starts).tolist(),
        "angle_release_followed_by_reactivation": sum(
            bool(np.any(starts > end)) for end in angle_exits
        ),
    }


def stop_cases(libs, cases, saved):
    baseline = {}
    for label in stop.SCENARIOS:
        baseline[label] = {}
        for case in cases:
            name = stop.key(case)
            p, sigma = stop.scenario(case, label)
            noise = np.random.default_rng(case["ms"]).normal(0, sigma, case["remaining_ms"])
            traces = stop.simulate(libs, case, p, noise)
            row = baseline[label][name] = {k: stop.metrics(y) for k, y in traces.items()}
            for variant, score in row.items():
                if label == "nominal":
                    assert score == next(x[variant] for x in saved[label]["cases"] if x["id"] == name)
                else:
                    assert (score["onset"] is not None) == (name in saved[label]["events"][variant])

    stress = []
    for case in cases:
        p, _ = stop.scenario(case, "nominal")
        noise = np.zeros(case["remaining_ms"])
        for amplitude in (-300, -200, -100, 100, 200, 300):
            for ramp in (0, 500):
                for mode in ("drive", "steer"):
                    load = (amplitude, 0) if mode == "drive" else (0, amplitude)
                    traces = stop.simulate(libs, case, p, noise, timed_load=(*load, 300, ramp))
                    stress.append({
                        "id": stop.key(case), "mode": mode, "amplitude": amplitude,
                        "ramp_ms": ramp, **{k: load_metrics(y) for k, y in traces.items()},
                    })
    return baseline, stress


def restart_cases(libs):
    rows = []
    for seed in (None, 1, 2, 3, 4):
        waves = {}

        def observe(rpm, plant, variant, segments):
            for leg, a in enumerate(segments, 1):
                direction = (-1) ** (leg - 1)
                start = np.flatnonzero(direction * a[:, 0] > .05)[0]
                move = [np.flatnonzero(a[start:, j] != 0) for j in (8, 9)]
                offsets = [int(v[0]) if len(v) else None for v in move]
                first = min(v for v in offsets if v is not None)
                fields = [2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 14, 15, 13]
                waves[rpm, plant, variant, leg] = {
                    "shaft_motion_ms": offsets,
                    "already_moving": (a[start - 1, 8:10] != 0).tolist(),
                    "scaled_ticks_before_motion": int(a[start:start + first, 6].sum()),
                    "scaled_ticks_first_1500": int(a[start:start + 1500, 6].sum()),
                    "samples": {
                        k: a[start + offset, fields].tolist()
                        for k, offset in {
                            "before": -1, "start": 0, "100": 100, "300": 300,
                            "500": 500, "1000": 1000, "motion": first,
                        }.items()
                    },
                }

        for row in repeated(libs, (15, 30), seed=seed, observe=observe):
            for leg, score in enumerate(row["legs"], 1):
                score.update(waves[row["rpm"], row["plant"], row["variant"], leg])
            rows.append({"seed": seed, **row})
    return rows


def id3(libs, case, onset):
    p, _ = stop.scenario(case, "nominal")
    traces = stop.simulate(libs, case, p, np.zeros(case["remaining_ms"]))
    return {
        k: {
            "first_m2_slip_ms": int(np.flatnonzero(y[:, 5] != 0)[0]),
            "samples": {i: y[i].tolist() for i in
                        (0, 199, int(np.flatnonzero(y[:, 5] != 0)[0]) - 1, onset)}
        }
        for k, y in traces.items()
    }


def main():
    snapshots = {stop.key(x): x for x in json.loads((SOURCE / "snapshots.json").read_text())}
    cases = [snapshots[name] for name in CASES]
    saved = json.loads((SOURCE / "results.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        libs = build(Path(tmp), variants_config=VARIANTS, loop=stop.HERE / "loop.c")
        baseline, stress = stop_cases(libs, cases, saved)
        drive_path = Path(tmp) / "drive"
        drive_path.mkdir()
        drive_libs = build(drive_path, variants_config=VARIANTS)
        restart = restart_cases(drive_libs)
        diagnosis = id3(libs, cases[-1], baseline["nominal"][CASES[-1]]["D"]["onset"])
    print(json.dumps({
        "cases": cases, "baseline": baseline, "stress": stress, "restart": restart,
        "restart_sample_fields": ["angle_error", "steer_applied_rounded", "drive_applied_rounded",
                                  "drive_i", "scaled", "m1_rpm", "m2_rpm", "steer_i",
                                  "steer_before_scale", "steer_after_scale", "m1_effort", "m2_effort",
                                  "steer_friction_ff_residual"],
        "id3_sample_fields": ["wheel_rpm", "angle_error_true", "m1_command", "m2_command",
                              "m1_rotor_delta", "m2_rotor_delta", "steer_i", "drive_i",
                              "d_active", "wheel_rpm_true", "guard_rejected", "scaled",
                              "angle_error_quantized", "steer_before_scale", "steer_p",
                              "drive_applied", "m1_external", "m2_external",
                              "m1_preload", "m2_preload", "m1_limit", "m2_limit", "m2_effort"],
        "id3": diagnosis,
    }, allow_nan=False))


if __name__ == "__main__":
    main()
