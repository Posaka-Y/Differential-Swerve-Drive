"""Measure board-local steering gain candidates against identical joint commands."""

import argparse
from contextlib import ExitStack
import ctypes
import json
import math
from pathlib import Path

import numpy as np

from drive import DEFAULT_ASSET, DRIVE_RATIO, DT, GEAR_EFFICIENCY, REPO, RPM_PER_RAD_S, SETTLE_SECONDS
from drive import STEER_RATIO, TORQUE_PER_RAW
from lab_batch import BatchControl, build_scene

LIBRARY = REPO / "tmp/isaac-steer-control-build/libdsd_sim_control.so"
GAIN_NAMES = ("angle_kp", "moving_angle_kp", "rate_kp", "rate_ki", "brake_ff",
              "brake_kp_multiplier", "accel_ff", "fast_rate_kp_multiplier", "friction_ff")
HOLD_SECONDS = 1.30
SETTLE_BAND_DEG = .5
SETTLE_DWELL_SECONDS = .10


def trapezoid(start, end, speed, acceleration):
    """Return a constant-rate test profile with ramps within the local rate guard."""
    distance = abs(end - start)
    peak = min(speed, math.sqrt(distance * acceleration))
    ramp = peak / acceleration
    cruise = max(0.0, (distance - peak * ramp) / peak)
    direction = math.copysign(1, end - start)
    duration = 2 * ramp + cruise

    def sample(time):
        if time < ramp:
            position, rate, accel = .5 * acceleration * time**2, acceleration * time, acceleration
        elif time < ramp + cruise:
            position, rate, accel = peak * (time - .5 * ramp), peak, 0
        elif time < duration:
            remaining = duration - time
            position, rate, accel = distance - .5 * acceleration * remaining**2, acceleration * remaining, -acceleration
        else:
            return end, 0, 0
        return start + direction * position, direction * rate, direction * accel

    return duration, ramp, cruise, sample


class MotionSample(ctypes.Structure):
    _fields_ = [(name, ctypes.c_float) for name in ("position", "velocity", "acceleration")]


class SteeringControl(BatchControl):
    def __init__(self, library, geometry, count, stack):
        super().__init__(library, geometry, count, stack)
        api = ctypes.CDLL(str(library))
        self.library_api = api
        pointer = ctypes.POINTER(ctypes.c_float)
        api.dsd_sim_get_steer_tuning.argtypes = [ctypes.c_void_p, pointer]
        api.dsd_sim_get_steer_tuning.restype = None
        api.dsd_sim_set_steer_tuning.argtypes = [ctypes.c_void_p, pointer]
        api.dsd_sim_set_steer_tuning.restype = ctypes.c_bool
        self.direct = api.dsd_sim_unit_step_batch
        self.direct.argtypes = self.step.argtypes[:4] + [self.step.argtypes[5]]
        self.direct.restype = None
        self.set_gains = api.dsd_sim_set_steer_tuning
        gains = (ctypes.c_float * len(GAIN_NAMES))()
        api.dsd_sim_get_steer_tuning(self.handles[0], gains)
        self.baseline = dict(zip(GAIN_NAMES, gains))
        self.duration = api.motion_profile_duration
        self.duration.argtypes = [ctypes.c_float] * 3
        self.duration.restype = ctypes.c_float
        self.sample = api.motion_profile_sample
        self.sample.argtypes = [ctypes.c_float] * 4
        self.sample.restype = MotionSample

    def configure(self, candidates):
        for handle, changes in zip(self.handles, candidates, strict=True):
            values = self.baseline | changes
            gains = (ctypes.c_float * len(GAIN_NAMES))(*(values[name] for name in GAIN_NAMES))
            if not self.set_gains(handle, gains):
                raise ValueError(f"Invalid steering gains: {values}")

    def joint_currents(self, targets, feedback):
        self.direct(self.handles, len(self.handles), targets, feedback, self.current)
        return self.current


def measure(args):
    import omni.physics.tensors
    import torch
    from isaaclab.sim import SimulationCfg, SimulationContext
    from isaaclab_physx.physics.physx_manager_cfg import PhysxCfg
    from pxr import UsdUtils

    sim = SimulationContext(SimulationCfg(
        device=args.device, dt=DT, physics_prim_path="/World/PhysicsScene",
        physics=PhysxCfg(), create_stage_in_memory=True,
    ))
    roots, _, geometry, zeros, signs, names = build_scene(sim.stage, args.usd, args.cases)
    sim.reset()
    sim.step(render=False)
    stage_id = UsdUtils.StageCache.Get().GetId(sim.stage).ToLongInt()
    tensor = omni.physics.tensors.create_simulation_view("torch", stage_id=stage_id)
    view = tensor.create_articulation_view(roots[0].replace("/env_00000/", "/env_*/"))
    paths = list(view.prim_paths)
    if set(paths) != set(roots):
        raise RuntimeError(f"Unexpected articulation paths: got {len(paths)}, expected {len(roots)}")
    by_path = dict(zip(roots, enumerate(args.cases)))
    ordered = [by_path[path] for path in paths]
    indices, cases = zip(*ordered, strict=True)
    count = len(cases)
    lanes = np.arange(count)
    active_modules = np.array([case["module"] for case in cases])
    angles = np.array([case["angle_deg"] for case in cases])
    starts = np.array([case.get("start_angle_deg", 0.0) for case in cases])
    trapezoids = np.array([case.get("profile", "quintic") == "trapezoid" for case in cases])
    signs = np.asarray(signs)
    zero_angles = np.asarray(zeros)
    steer = [view.shared_metatype.dof_names.index(pair[0]) for pair in names]
    wheel = [view.shared_metatype.dof_names.index(pair[1]) for pair in names]
    steer_indices = torch.tensor(steer, device=args.device)
    wheel_indices = torch.tensor(wheel, device=args.device)
    efforts = torch.zeros_like(view.get_dof_positions())
    ids = torch.arange(count, dtype=torch.int32, device=args.device)
    feedback = np.empty((count, 3, 3), dtype=np.float32)
    delays = np.array([case.get("feedback_delay_ms", 0) for case in cases], dtype=int)
    history_size = int(delays.max()) + 1  # DT is 1 ms.
    feedback_history = np.empty((history_size, *feedback.shape), dtype=np.float32)
    feedback_tick = 0
    targets = np.zeros((count, 3, 4), dtype=np.float32)
    torque = np.array([case["torque_scale"] for case in cases])[:, None] * TORQUE_PER_RAW * GEAR_EFFICIENCY
    peak_raw = np.zeros(count)
    instantaneous_peak = np.zeros(count)
    saturation_samples = np.zeros(count, dtype=int)
    max_root_tilt = np.zeros(count)

    def step(control, track=None):
        nonlocal feedback_tick
        positions = view.get_dof_positions().cpu().numpy()
        velocities = view.get_dof_velocities().cpu().numpy()
        absolute = np.rad2deg(positions[:, steer]) * signs + zero_angles
        # AMT222A-V supplies 4096 steps/rev, and C620 reports integer rotor rpm.
        feedback[:, :, 0] = np.rint(absolute * 4096 / 360) * 360 / 4096
        common = velocities[:, steer] * signs * RPM_PER_RAD_S / STEER_RATIO
        diff = velocities[:, wheel] * RPM_PER_RAD_S / DRIVE_RATIO
        motor1, motor2 = np.rint((common + diff) * 19), np.rint((common - diff) * 19)
        feedback[:, :, 1] = (motor1 + motor2) * (STEER_RATIO / 38)
        feedback[:, :, 2] = (motor1 - motor2) * (DRIVE_RATIO / 38)
        controller_feedback = feedback
        if history_size > 1:
            if feedback_tick == 0:
                feedback_history[:] = feedback
            feedback_history[feedback_tick % history_size] = feedback
            controller_feedback = feedback_history[(feedback_tick - delays) % history_size, lanes]
            feedback_tick += 1
        currents = control.joint_currents(targets, controller_feedback).astype(np.int32)
        efforts[:, steer_indices] = torch.as_tensor(
            (currents[:, :, 0] + currents[:, :, 1]) * torque * signs / STEER_RATIO,
            dtype=efforts.dtype, device=args.device)
        efforts[:, wheel_indices] = torch.as_tensor(
            (currents[:, :, 0] - currents[:, :, 1]) * torque / DRIVE_RATIO,
            dtype=efforts.dtype, device=args.device)
        view.set_dof_actuation_forces(efforts, ids)
        if track is not None:
            instantaneous_peak[:] = np.max(np.abs(currents[lanes, active_modules]), axis=1)
            np.maximum(instantaneous_peak, peak_raw, out=peak_raw, where=track)
            saturation_samples[:] += track & (instantaneous_peak >= 4000)
            pose = view.get_root_transforms().cpu().numpy()
            np.maximum(np.sum(pose[:, 3:5] ** 2, axis=1), max_root_tilt, out=max_root_tilt, where=track)
        sim.step(render=False)
        return ((absolute - zero_angles)[lanes, active_modules],
                (velocities[:, steer] * signs * RPM_PER_RAD_S)[lanes, active_modules])

    with ExitStack() as stack:
        control = SteeringControl(args.library, geometry, count, stack)
        control.configure([case["gains"] for case in cases])
        limits = view.get_dof_max_velocities().clone()
        limits[:, steer], limits[:, wheel] = control.velocity_limits
        if trapezoids.any():
            # Permit measured overspeed on the limit test. The controller still
            # clamps its own command at 90 rpm.
            steer_ceiling = control.velocity_limits[1] * STEER_RATIO / DRIVE_RATIO
            limits[torch.as_tensor(lanes[trapezoids], device=args.device)[:, None], steer_indices] = steer_ceiling
        view.set_dof_max_velocities(limits, ids.to(limits.device))
        for _ in range(round(SETTLE_SECONDS / DT)):
            sim.step(render=False)
        targets[:, :, 0] = zero_angles
        command_zero = zero_angles[active_modules]
        if np.any(starts):
            approach = 1.25
            for tick in range(round((approach + .4) / DT)):
                for lane, start in enumerate(starts):
                    value = control.sample(0, start, approach, tick * DT)
                    targets[lane, active_modules[lane], :3] = (
                        command_zero[lane] + value.position, value.velocity, value.acceleration)
                step(control)
        targets[lanes, active_modules, 3] = [case["wheel_rpm"] for case in cases]
        for _ in range(round(.30 / DT)):
            step(control)
        profile_parameters = [(case.get("profile", "quintic"), start, case["angle_deg"],
                               case["profile_deg_s"], case["profile_deg_s2"])
                              for case, start in zip(cases, starts, strict=True)]
        unique_profiles = set(profile_parameters)
        trapezoid_profiles = {key: trapezoid(*key[1:]) for key in unique_profiles if key[0] == "trapezoid"}
        durations = {key: (trapezoid_profiles[key][0] if key in trapezoid_profiles
                           else control.duration(key[2] - key[1], *key[3:]))
                     for key in unique_profiles}
        stops = np.array([math.ceil((durations[key] + HOLD_SECONDS) / DT) for key in profile_parameters])
        total_samples = int(stops.max())
        sample_times = np.arange(total_samples) * DT
        profiles = {}
        for key, duration in durations.items():
            if key in trapezoid_profiles:
                samples = [trapezoid_profiles[key][3](t) for t in sample_times]
            else:
                values = (control.sample(key[1], key[2] - key[1], duration, t) for t in sample_times)
                samples = [(s.position, s.velocity, s.acceleration) for s in values]
            profiles[key] = np.array(samples, dtype=np.float32)
        commands = np.stack([profiles[key] for key in profile_parameters], axis=1)
        measured = np.empty((total_samples, count))
        measured_rpm = np.empty_like(measured)
        current_history = np.empty((total_samples, count), dtype=np.int16) if args.trace else None
        for index, command in enumerate(commands):
            targets[lanes, active_modules, :3] = command
            targets[lanes, active_modules, 0] += command_zero
            measured[index], measured_rpm[index] = step(control, track=index < stops)
            if current_history is not None:
                current_history[index] = instantaneous_peak

        results = []
        for lane, case in enumerate(cases):
            duration = durations[profile_parameters[lane]]
            stop = stops[lane]
            t = sample_times[:stop]
            actual = measured[:stop, lane]
            actual_rpm = measured_rpm[:stop, lane]
            final_error = np.abs(actual - angles[lane])
            during = t <= duration
            # Require a full 100 ms dwell and keep the angle inside the band until end.
            last_outside = np.flatnonzero(final_error > SETTLE_BAND_DEG)
            next_index = last_outside[-1] + 1 if last_outside.size else 0
            finite = (np.isfinite(actual).all() and np.isfinite(actual_rpm).all()
                      and np.isfinite(max_root_tilt[lane]))
            settled = (finite and stop - next_index >= round(SETTLE_DWELL_SECONDS / DT)
                       and max_root_tilt[lane] <= .1)
            error = actual - commands[:stop, lane, 0]
            result = {
                **case, "environment": indices[lane], "profile_s": duration,
                "failed": bool(not finite or max_root_tilt[lane] > .1),
                "settle_s": float(t[next_index]) if settled else None,
                "tracking_rms_deg": float(np.sqrt(np.mean(error[during]**2))) if finite else None,
                "overshoot_deg": float(max(0, np.max((actual - angles[lane])
                                                     * np.sign(angles[lane] - starts[lane])))) if finite else None,
                "peak_current_raw": int(peak_raw[lane]),
                "saturation_s": float(saturation_samples[lane] * DT),
                "final_error_deg": float(final_error[-1]) if finite else None,
                "peak_steer_rpm": float(np.max(np.abs(actual_rpm))) if finite else None,
            }
            if trapezoids[lane] and finite:
                _, ramp, cruise, _ = trapezoid_profiles[profile_parameters[lane]]
                at_speed = (t >= ramp) & (t < ramp + cruise)
                motion_rpm = actual_rpm[at_speed] * np.sign(angles[lane] - starts[lane])
                result.update({
                    "cruise_duration_s": cruise,
                    "cruise_mean_rpm": float(np.mean(motion_rpm)) if motion_rpm.size else None,
                    "cruise_rate_rms_error_rpm": float(np.sqrt(np.mean(
                        (motion_rpm - case["profile_deg_s"] / 6)**2))) if motion_rpm.size else None,
                })
            if args.trace and finite:
                sample = slice(0, stop, 5)
                result["trace"] = {
                    "time_s": t[sample].tolist(),
                    "target_deg": commands[sample, lane, 0].tolist(),
                    "measured_deg": actual[sample].tolist(),
                    "target_rpm": (commands[sample, lane, 1] / 6).tolist(),
                    "measured_rpm": actual_rpm[sample].tolist(),
                    "peak_current_raw": current_history[sample, lane].tolist(),
                }
            results.append(result)
        return {"baseline_gains": control.baseline, "cases": sorted(results, key=lambda row: row["environment"])}


def read_gains(gains):
    if (not isinstance(gains, dict) or set(gains) - set(GAIN_NAMES)
            or not all(type(value) in (int, float) and math.isfinite(value) for value in gains.values())):
        raise ValueError(f"Invalid steering gains: {gains}")
    return gains


def load_cases(path, profile):
    cases = json.loads(path.read_text())
    if not isinstance(cases, list) or not cases:
        raise ValueError("Expected a nonempty list of joint cases")
    for case in cases:
        angle, speed, accel, wheel, friction, torque = (case[key] for key in
            ("angle_deg", "profile_deg_s", "profile_deg_s2", "wheel_rpm", "friction", "torque_scale"))
        delay = case.get("feedback_delay_ms", 0)
        start = case.get("start_angle_deg", 0.0)
        if (not all(map(math.isfinite, (angle, start, speed, accel, wheel, friction, torque)))
                or abs(angle) > 90 or abs(start) > 90 or angle == start
                or case.get("profile", "quintic") not in ("quintic", "trapezoid")
                or not 0 < speed <= 540 or not 0 < accel <= 2880
                or abs(wheel) > 200 or not .05 <= friction <= 1.5 or not .5 <= torque <= 1.5
                or type(case["module"]) is not int or not 0 <= case["module"] < 3
                or type(delay) is not int or not 0 <= delay <= 5):
            raise ValueError(f"Invalid joint case: {case}")
        case["gains"] = profile | read_gains(case.get("gains", {}))
    return cases


def main():
    from isaaclab.app import AppLauncher

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usd", type=Path, default=DEFAULT_ASSET)
    parser.add_argument("--library", type=Path, default=LIBRARY)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--gain-profile", type=Path, help="base gains to apply on top of the firmware defaults")
    parser.add_argument("--trace", action="store_true", help="record angle and current at 5 ms for each case")
    AppLauncher.add_app_launcher_args(parser)
    args = parser.parse_args()
    inputs = (args.cases, args.gain_profile, args.usd, args.library)
    if args.output.suffix != ".json" or any(path and args.output.resolve() == path.resolve() for path in inputs):
        parser.error("use a separate result file")
    try:
        profile = read_gains(json.loads(args.gain_profile.read_text())) if args.gain_profile else {}
        args.cases = load_cases(args.cases, profile)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    args.usd = args.usd.resolve(strict=True)
    args.library = args.library.resolve(strict=True)
    app = AppLauncher(args).app
    try:
        result = measure(args)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    finally:
        app.close()


if __name__ == "__main__":
    main()
