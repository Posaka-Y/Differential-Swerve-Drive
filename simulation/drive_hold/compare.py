"""Stage 1 drive-only SIL: pinned DEV6 app + current shared controller."""

import argparse
import ctypes
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from tools.constants.robot_constants import DRIVE

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
BASE = "ede00537a1c23aee2ee69d5f004c76e5c595dc3e"
# Parameter scenarios in the motor output frame. Not identified floor loads.
PLANTS = {
    # inertia, breakaway, kinetic, viscous, current lag ticks, pair imbalance, angle offset
    "light": [1.9, 420, 190, 1, 2, 0, 0],
    "medium": [2.5, 680, 260, 2, 3, 0.05, 0],
    "heavy": [3.1, 870, 325, 4, 4, -0.1, 0],
}
VARIANTS = {
    "A": [],
    "B": ["-DDSD_SIL_STEER_FF_WIDTH=0.25f"],
    "C": ["-DDSD_SIL_REVERSAL_RELEASE"],
}


def build(path, *, variants_config=None, loop=None):
    # The deployed changes to main concern telemetry. The application, codec
    # and controller baseline come from the exact DEV6 source_base.
    run = subprocess.run
    archive = run(
        [
            "git",
            "archive",
            BASE,
            "central_firmware/include",
            "firmware/include",
            "firmware/src",
            "firmware/canonical",
        ],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
    )
    run(["tar", "xf", "-", "-C", path], input=archive.stdout, check=True)
    fw = path / "firmware"
    app = fw / "canonical"
    common = [
        "cc",
        "-std=c11",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-O2",
        "-I",
        app,
        "-I",
        fw / "include",
        "-I",
        path / "central_firmware/include",
        app / "drive_v3_app.c",
        fw / "src/control/unit_controller.c",
        fw / "src/config/unit_control_defaults.c",
        fw / "src/control/can_fault_policy.c",
        fw / "src/protocol/drive_v2.c",
        fw / "src/protocol/sensor_codec.c",
    ]
    if loop is not None:
        shutil.copyfile(
            ROOT / "firmware/include/control/c620_rpm_guard.h",
            fw / "include/control/c620_rpm_guard.h",
        )
    variants_config = VARIANTS if variants_config is None else variants_config
    variants = {}
    for name, flags in [("stock", []), *variants_config.items()]:
        if name == "A":
            for rel in (
                "src/control/unit_controller.c",
                "include/control/unit_controller.h",
                "include/control/reversal_release.h",
            ):
                shutil.copyfile(ROOT / "firmware" / rel, fw / rel)
        test = path / "app_test"
        run(
            [*common, *flags, app / "drive_v3_app_test.c", "-o", test, "-lm"],
            check=True,
        )
        run([test], check=True)
        lib = path / (name + ".so")
        run(
            [
                *common,
                *flags,
                "-shared",
                "-fPIC",
                loop or HERE / "plant.c",
                "-o",
                lib,
                "-lm",
            ],
            check=True,
        )
        libdata = ctypes.CDLL(str(lib))
        fn = libdata.run_unit if loop is None else libdata.run_hold
        arr = np.ctypeslib.ndpointer
        fn.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            arr(np.int32, 2, flags="C_CONTIGUOUS")
            if loop is None
            else arr(float, 1, flags="C_CONTIGUOUS"),
            arr(float, 1, flags="C_CONTIGUOUS"),
            arr(float, 1, flags="C_CONTIGUOUS"),
            arr(float, 2, flags="C_CONTIGUOUS"),
        ]
        fn.restype = ctypes.c_int
        variants[name] = fn
    return variants


def simulate(variants, unit, ref, params, noise):
    n = len(ref) * 5
    if ref.shape != (len(ref), 5) or not n or noise.shape != (n,) or len(params) != 7:
        raise ValueError("invalid simulation dimensions")
    runs = {}
    for key, fn in variants.items():
        y = np.empty((n, 16))
        rc = fn(
            unit,
            len(ref),
            np.ascontiguousarray(ref, dtype=np.int32),
            noise,
            np.array(params, dtype=float),
            y,
        )
        if rc or not np.isfinite(y).all():
            raise ValueError((unit, key, rc))
        runs[key] = y
    if not np.array_equal(runs.pop("stock"), runs["A"]):
        raise AssertionError("default changed against DEV6")
    return runs


def rms(x):
    return float(np.mean(x * x) ** 0.5)


def hold(y):
    s = y[:, 3]
    return {
        "jumps": int(sum(abs(np.diff(s)) > 300)),
        "steer_rms": rms(s),
        "max_step": float(abs(np.diff(s)).max()),
        "err_deg": float(abs(y[:, 2]).max()),
        "wheel_peak": float(abs(y[:, 1]).max()),
        "motor_peak": float((abs(s) + abs(y[:, 4])).max()),
    }


def scores(y):
    r, v, e, s, d, integral, sat, release, _, _ = y.T
    direction = np.sign(r[np.flatnonzero(abs(r) > 0.05)[-1]])
    start = np.flatnonzero(direction * r > 0.05)[0]
    h = hold(y[-2000:])
    ramp = slice(start, start + 2600)
    peak = abs(r).max()

    def first(x):
        hits = np.flatnonzero(x >= peak / 2)
        return int(hits[0]) if len(hits) else None

    actual = first(v[ramp] * direction)
    requested = first(r[ramp] * direction)
    return {
        "hold": h,
        "reverse_ms": int(start),
        "pre_i": float(direction * integral[start - 1]),
        "negative_area": float(
            np.maximum(0, -direction * d[start : start + 200]).sum() / 1000
        ),
        "correction": float(abs(release).sum()),
        "half_ms": actual - requested if actual is not None else None,
        "peak_accel_rpm_s": float(abs(np.diff(v[ramp])).max() * 1000),
        "motor_rms": float(np.sqrt(np.mean(s * s + d * d))),
        "overspeed": float(max(0, (direction * v[ramp]).max() - peak)),
        "peak_current": float(max(abs(s) + abs(d))),
        "steer_error": float(abs(e[ramp]).max()),
        "wheel_rms": rms(v - r),
        "sat_ms": int(sat.sum()),
    }


def compare(variants, logs):
    from tools.fullrate.hold_review import EXTRA, TRIALS, commands

    records = []
    for j, name in enumerate(TRIALS + EXTRA):
        refs = commands(logs / ("cross-cycle-20261220-" + name), None)
        for unit in (1, 2, 3):
            ref = np.array([refs[k][unit - 1] for k in sorted(refs)], dtype=np.int32)
            noise = np.random.default_rng(100 * j + unit).normal(0, 0.016, 5 * len(ref))
            for label, p in PLANTS.items():
                runs = simulate(variants, unit, ref, p, noise)
                result = {k: scores(y) for k, y in runs.items()}
                start = result["A"]["reverse_ms"]
                if not np.array_equal(runs["A"][:start], runs["C"][:start]):
                    raise AssertionError("C changed outbound")
                records.append(
                    {"trial": name, "unit": unit, "plant": label, "results": result}
                )
    return records


def repeated(variants, speeds=(15, 30, 45, 60), *, seed=None, observe=None):
    """Three paired low-speed runs within one simulated permission session.

    Reference-only trapezoids, not a hardware runner. Inspect drift/integrator
    carryover without imposing a measured closed-loop chassis trajectory.
    """
    results = []
    for rpm in speeds:
        slope = 0.25 * 60 / (2 * np.pi * DRIVE["wheel_radius_m"])
        ramp = rpm / slope
        length = 0.8 / (rpm * 2 * np.pi * DRIVE["wheel_radius_m"] / 60) + ramp
        t = np.arange(0, length + 4, 0.005)
        speed = np.clip(np.minimum(t, length - t) * slope, 0, rpm)
        leg = np.zeros((len(t), 5), np.int32)
        leg[:, 0] = 60000
        leg[:, 3] = np.rint(speed * 1000)
        leg[:, 4] = np.rint(np.diff(speed, append=0) * 200000)
        refs = [leg.copy() for _ in range(6)]
        for backward in refs[1::2]:
            backward[:, 3:] *= -1
        ref = np.concatenate([leg[-600:], *refs])
        noise = np.random.default_rng(rpm if seed is None else seed).normal(0, 0.016, len(ref) * 5)
        for label, p in PLANTS.items():
            runs = simulate(variants, 2, ref, p, noise)
            for name, y in runs.items():
                segments = np.split(y[3000:], 6)
                if observe is not None:
                    observe(rpm, label, name, segments)
                legs = []
                for i, a in enumerate(segments):
                    sign = (-1) ** i

                    def half(v, sign=sign, rpm=rpm):
                        idx = np.flatnonzero(sign * v >= rpm / 2)
                        if not len(idx):
                            raise ValueError("half speed never reached")
                        return int(idx[0])

                    legs.append(
                        {
                            "half_ms": half(a[:, 1]) - half(a[:, 0]),
                            "correction": float(abs(a[:, 7]).sum()),
                            "peak_hold_rpm": float(abs(a[-3000:, 1]).max()),
                            "rest_jumps": hold(a[-2000:])["jumps"],
                            "displacement_mm": float(
                                a[:, 1].sum() * 2 * np.pi * DRIVE["wheel_radius_m"] / 60
                            ),
                        }
                    )
                results.append(
                    {"variant": name, "rpm": rpm, "plant": label, "legs": legs}
                )
    return results


def quantization(variants):
    # 60 degrees between AMT counts, with controlled shaft offsets and sensor noise.
    ref = np.zeros((600, 5), dtype=np.int32)
    ref[:, 0] = 60000
    results = []
    for bias in np.linspace(-0.044, 0.044, 9):
        for sigma in (0.008, 0.016, 0.030):
            noise = np.random.default_rng(45).normal(0, sigma, len(ref) * 5)
            runs = simulate(variants, 2, ref, [*PLANTS["medium"][:6], bias], noise)
            results.append(
                {
                    "bias": bias,
                    "sigma": sigma,
                    "results": {k: hold(y[-2000:]) for k, y in runs.items()},
                }
            )
    return results


def step_checks(variants):
    """Steering acquisition and same-direction restart controls without MCAP."""
    records = []
    for label, p in PLANTS.items():
        for delta in [-1200, -450, -200, 200, 450, 1200]:
            ref = np.zeros((800, 5), np.int32)
            ref[:, 0] = 60000
            ref[100:, 0] += delta
            noise = np.random.default_rng(3).normal(0, 0.016, len(ref) * 5)
            runs = simulate(variants, 2, ref, p, noise)
            if not np.array_equal(runs["A"], runs["C"]):
                raise AssertionError("C changed steering-only trial")
            scores_by_variant = {}
            for name, y in runs.items():
                err = abs(y[500:, 2])
                bad = np.flatnonzero(err > 0.1)
                settled = int(bad[-1] + 1) if len(bad) else 0
                scores_by_variant[name] = {
                    "settled_ms": settled if settled <= len(err) - 200 else None,
                    "final_error_deg": float(err[-1]),
                    "peak_wheel_rpm": float(abs(y[:, 1]).max()),
                }
            records.append(
                {"plant": label, "step_mdeg": delta, "results": scores_by_variant}
            )
        for sign in (-1, 1):
            ref = np.zeros((2000, 5), np.int32)
            ref[:, 0] = 60000
            # Both departures in the same direction, separated by a 3 s dwell.
            ref[100:600, 3] = ref[1200:1700, 3] = sign * 30000
            y = simulate(variants, 1, ref, p, np.zeros(len(ref) * 5))
            if not np.array_equal(y["A"], y["C"]):
                raise AssertionError("C changed same-direction restart")
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "logs",
        type=Path,
        nargs="?",
        help="Optional root of seven recorded trial directories",
    )
    args = parser.parse_args()
    base = ROOT / "firmware/build"
    base.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        versions = build(Path(tmp))
        report = {
            "base": BASE,
            "variants": VARIANTS,
            "plants": PLANTS,
            "quantization": quantization(versions),
            "steps": step_checks(versions),
            "repeated": repeated(versions),
            "runs": compare(versions, args.logs) if args.logs else [],
        }
        print(json.dumps(report, allow_nan=False))
