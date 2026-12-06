"""Compare F405 yaw observations and STM32 unit tuning on grounded straight runs."""

import argparse
import ctypes
import hashlib
import json
import math
from pathlib import Path
import random
import traceback

from drive import DEFAULT_ASSET, DEFAULT_LIBRARY, chassis_heading, start_app
from heading_hold_trials import CHECK, TRAIN, trial
from steer_tune import GAIN_NAMES

BASELINE = "50hz_stock"
IMU = {"50hz": (50, 0.), "50hz_lpf": (50, .020), "100hz": (100, 0.)}
# Kp/ Ki scale, steady friction feedforward scale, saturation back-calculation.
WHEEL = {"moderate": (1., .90, .85, 4.), "low_ff": (1., .75, .10, 10.)}
DRIVE = {"stock": (None, False), "steer": (None, True),
         "wheel": ("moderate", False), "wheel_steer": ("moderate", True),
         "low_ff": ("low_ff", False), "low_ff_steer": ("low_ff", True)}
QUANTUM_DEG_S = 2000. / 32768
NOISE_DEG_S = .12
RESIDUAL_BIAS_DEG_S = .015
STEER = json.loads(Path(__file__).with_name("steer_tune_response_2026-11-29.json").read_text())


class F405Yaw:
    def __init__(self, api, driver, sensor, seed, resources):
        self.driver = driver
        self.period_us = 1_000_000 // sensor[0]
        self.alpha = -math.expm1(-1. / (sensor[0] * sensor[1])) if sensor[1] else 1.
        self.random = random.Random(seed)
        self.api = api
        self.handle = api.dsd_f405_create()
        if not self.handle:
            raise MemoryError("F405 state allocation failed")
        resources.callback(api.dsd_f405_destroy, self.handle)
        self.origin, _ = chassis_heading(driver.bench.articulation, 0.)
        self.yaw = ctypes.c_float()
        self.rate = 0.
        self.stationary = True

    def sample(self):
        art = self.driver.bench.articulation
        now_us = self.driver.steps * 1000
        _, true_rate = chassis_heading(art, self.origin)
        fresh = now_us % self.period_us == 0
        noisy_rate = true_rate + self.random.gauss(RESIDUAL_BIAS_DEG_S, NOISE_DEG_S)
        if fresh:
            quantized_rate = round(noisy_rate / QUANTUM_DEG_S) * QUANTUM_DEG_S
            self.rate += self.alpha * (quantized_rate - self.rate)
        fault = self.api.dsd_f405_update(
            self.handle, now_us, math.radians(self.rate), fresh, self.stationary, ctypes.byref(self.yaw))
        if fault:
            raise RuntimeError(f"F405 yaw fault {fault:#x} at {now_us} us")
        vx, vy = art.get_root_velocities()[0, :2].tolist()
        self.stationary = math.hypot(vx, vy) < .005 and abs(true_rate) < .25

    def observe(self, _art, reference):
        angle = self.origin + math.degrees(self.yaw.value)
        return reference + math.remainder(angle - reference, 360.), self.rate


def load_f405(path):
    api = ctypes.CDLL(str(path))
    ptr, f32 = ctypes.c_void_p, ctypes.c_float
    api.odom_gyro_selftest.argtypes = []
    api.odom_gyro_selftest.restype = ctypes.c_uint32
    if api.odom_gyro_selftest():
        raise RuntimeError("Native odom_gyro self-test failed")
    api.dsd_f405_create.argtypes = []
    api.dsd_f405_create.restype = ptr
    api.dsd_f405_destroy.argtypes = [ptr]
    api.dsd_f405_destroy.restype = None
    api.dsd_f405_update.argtypes = [
        ptr, ctypes.c_uint64, f32, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(f32)]
    api.dsd_f405_update.restype = ctypes.c_uint32
    return api


def tune_drive(firmware, wheel, steer):
    ptr, f32 = ctypes.c_void_p, ctypes.c_float
    lib, handle = firmware.library, firmware.handle
    if wheel is not None:
        lib.dsd_sim_configure_wheel_bench.argtypes = [ptr, f32, f32, f32, f32]
        lib.dsd_sim_configure_wheel_bench.restype = ctypes.c_bool
        if not lib.dsd_sim_configure_wheel_bench(handle, *WHEEL[wheel]):
            raise ValueError("Rejected wheel tuning")
    if steer:
        get, set_ = lib.dsd_sim_get_steer_tuning, lib.dsd_sim_set_steer_tuning
        get.argtypes = set_.argtypes = [ptr, ctypes.POINTER(f32)]
        get.restype, set_.restype = None, ctypes.c_bool
        gains = (f32 * len(GAIN_NAMES))()
        get(handle, gains)
        for index, name in enumerate(GAIN_NAMES):
            gains[index] = STEER.get(name, gains[index])
        if not set_(handle, gains):
            raise ValueError("Rejected steer tuning")


def write_json(path, data):
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    pending.replace(path)


def worst(rows, key):
    return max(row[key] for row in rows)


def improves(candidate, baseline):
    return (worst(candidate, "peak_yaw_deg") < worst(baseline, "peak_yaw_deg")
            and worst(candidate, "peak_left_m") <= worst(baseline, "peak_left_m")
            and all(row["distance_m"] >= .90 * base["distance_m"]
                    and row["peak_target_rpm"] <= row["rpm"] + .001
                    for row, base in zip(candidate, baseline, strict=True)))


def compare(args):
    api = load_f405(args.f405_library)
    imu_cases = [TRAIN[0], TRAIN[4]] if args.smoke else TRAIN
    profiles = {f"{sensor}_{drive}": (imu, tuning)
                for sensor, imu in IMU.items() for drive, tuning in DRIVE.items()}
    summary = args.output / "summary.json"
    report = {
        "status": "running", "smoke": args.smoke, "completed": 0,
        "planned_training": len(profiles) * len(imu_cases),
        "planned_check": None,
        "imu_hz_and_filter_tau_s": IMU, "wheel_tuning": WHEEL,
        "steer_tuning": STEER, "drive_profiles": DRIVE,
        "gyro_noise_deg_s": NOISE_DEG_S, "residual_bias_deg_s": RESIDUAL_BIAS_DEG_S,
        "control_library_sha256": hashlib.sha256(args.library.read_bytes()).hexdigest(),
        "f405_library_sha256": hashlib.sha256(args.f405_library.read_bytes()).hexdigest(),
        "training": {}, "check": {},
    }

    def run_group(group, names, cases):
        for name in names:
            sensor, tuning = profiles[name]
            rows = report[group][name] = []
            for i, case in enumerate(cases, 1):
                def setup(driver, resources):
                    tune_drive(driver.bench.plant.firmware, *tuning)
                    seed = i + (1000 if group == "check" else 0)
                    observer = F405Yaw(api, driver, sensor, seed, resources)
                    driver.heading_hold.observe = observer.observe
                    return observer.sample

                path = args.output / f"{group}-{name}-{i:02d}.json"
                result = trial(args, "current", case, path, setup)
                rows.append(result)
                report["completed"] += 1
                write_json(summary, report)
                print(group, name, json.dumps(result), flush=True)

    write_json(summary, report)
    try:
        run_group("training", profiles, imu_cases)
        training = report["training"]
        baseline = training[BASELINE]
        eligible = [name for name, data in training.items() if improves(data, baseline)]
        selected = min(eligible, key=lambda name: (
            worst(training[name], "peak_yaw_deg"), worst(training[name], "peak_left_m")),
            default=BASELINE)
        report["selected"] = selected
        names = list(dict.fromkeys((BASELINE, selected)))
        report["planned_check"] = 0 if args.smoke else len(names) * len(CHECK)
        if not args.smoke:
            run_group("check", names, CHECK)
            report["check_improved"] = improves(report["check"][selected], report["check"][BASELINE])
        report["status"] = "completed"
    except Exception:
        report["status"] = "failed"
        raise
    finally:
        write_json(summary, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usd", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    parser.add_argument("--f405-library", type=Path,
                        default=DEFAULT_LIBRARY.with_name("libdsd_sim_f405.so"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    args.usd = args.usd.resolve(strict=True)
    args.library = args.library.resolve(strict=True)
    args.f405_library = args.f405_library.resolve(strict=True)
    args.output.mkdir(parents=True, exist_ok=False)
    app = start_app()
    status = 1
    try:
        compare(args)
        status = 0
    except Exception:
        traceback.print_exc()
    finally:
        app.close(exit_code=status)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
