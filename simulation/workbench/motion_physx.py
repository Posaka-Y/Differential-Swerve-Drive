"""Isolated Isaac Sim worker for planned, supervised motion predictions."""
import csv
import ctypes
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
import traceback

from motion_predict import CSV_FIELDS, DISTANCE_NEUTRAL_S, DISTANCE_RPM_SCALE, MM_PER_RPM_S, _timed_phases

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "simulation/isaac_sim"))
sys.path.insert(0, str(ROOT / "tools/linux"))
from straight_speed_ramp import distance_rpm, ramp_timeout_allowance  # noqa: E402
from auto_straight import Limits  # noqa: E402
from drive import chassis_heading, open_bench, start_app  # noqa: E402
from ground_physx_replay import ChassisOnly  # noqa: E402
from odom_feedback import PoseSample, YawFeedback, load_lib  # noqa: E402
from right_wall_straight import ParallelBridge, RUNNER_DT  # noqa: E402

PHYSICS_DT = 0.005
CONTROL_TICKS = round(PHYSICS_DT / .001)
TRACE_TICKS = round(.020 / PHYSICS_DT)
RUNNER_TICKS = round(RUNNER_DT / PHYSICS_DT)
STEER_OFFSET_LIMIT_DEG = 5.0


def _validate_steer_offset(value):
    if value is None:
        return 0.0
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("steer_offset_deg must be a finite number in [-5.0, 5.0]")
    if not -STEER_OFFSET_LIMIT_DEG <= value <= STEER_OFFSET_LIMIT_DEG or not math.isfinite(value):
        raise ValueError("steer_offset_deg must be a finite number in [-5.0, 5.0]")
    return float(value)


class BenchMotion:
    def __init__(self, bench, library, trace, steer_offset_deg=0.0):
        self.bench = bench
        self.trace = trace
        self.steer_offset_deg = _validate_steer_offset(steer_offset_deg)
        self.out_y_mm = None
        self.out_max_abs_y_mm = None
        lib = load_lib(library)
        self.bridge = ParallelBridge(lib, bench)
        self.yaw_feedback = YawFeedback(verified_sign=1, lib=lib)
        self.yaw = chassis_heading(bench.articulation, 0)[0]
        self.origin_yaw = self.yaw
        self.cos, self.sin = math.cos(math.radians(self.yaw)), math.sin(math.radians(self.yaw))
        self.origin = tuple(map(float, bench.articulation.get_root_transforms()[0, :2]))
        self.ticks = 0
        self.pose = self._read()
        self._write("start", 0.0)
        lib.rc_spin_targets.argtypes = [
            ctypes.c_void_p, ctypes.c_float, ctypes.POINTER(ctypes.c_float), ctypes.c_uint32,
            ctypes.c_uint32, ctypes.POINTER(ctypes.c_float), ctypes.c_float, ctypes.POINTER(ctypes.c_float),
        ]
        lib.rc_spin_targets.restype = ctypes.c_int

    @property
    def seconds(self):
        return self.ticks * PHYSICS_DT

    def close(self):
        self.bridge.close()
        self.yaw_feedback.close()

    def _read(self):
        articulation = self.bench.articulation
        px, py = map(float, articulation.get_root_transforms()[0, :2])
        dx, dy = px - self.origin[0], py - self.origin[1]
        vx, vy = map(float, articulation.get_root_velocities()[0, :2])
        self.yaw, yaw_rate = chassis_heading(articulation, self.yaw)
        return PoseSample(
            self.yaw - self.origin_yaw, yaw_rate, self.cos * vx + self.sin * vy, -self.sin * vx + self.cos * vy,
            (1, 1, 1), self.seconds, 2, 63, (self.cos * dx + self.sin * dy) * 1000,
            (-self.sin * dx + self.cos * dy) * 1000,
        )

    def _write(self, phase, rpm):
        p = self.pose
        self.trace.writerow((round(self.seconds, 6), phase, p.x_mm, p.y_mm, p.yaw_deg,
                             p.vx_mps * 1000, p.vy_mps * 1000, p.yaw_rate_degps, rpm))

    def _steer(self, rpm, degrees, tracking, spin):
        angles = self.bench.plant.read_joints()
        feedback = self.yaw_feedback
        bridge = self.bridge
        wheel = angles[2::3]
        if spin:
            feedback.hold_release()
            target = feedback.spin(RUNNER_DT, -rpm, min(map(abs, wheel)), self.pose) if rpm else 0.0
            if not bridge.lib.rc_spin_targets(
                bridge.context, target, bridge.tangents, int(tracking), 7,
                (ctypes.c_float * 6)(*angles[::3], *wheel), RUNNER_DT, bridge.targets,
            ):
                raise RuntimeError("The shared steering core rejected the spin request")
        else:
            if degrees or not rpm:
                feedback.hold_release()
            correction = feedback.hold(self.seconds, RUNNER_DT, rpm, self.pose) if rpm and not degrees else 0.0
            steer_deg = degrees + self.steer_offset_deg if rpm and self.steer_offset_deg else degrees
            bridge.update((rpm, steer_deg, correction), tracking, angles[::3], wheel)

    def advance(self, phase, rpm, degrees, tracking, spin):
        if self.ticks % RUNNER_TICKS == 0:
            self._steer(rpm, degrees, tracking, spin)
        self.bench.plant.step_module_targets(self.bridge.targets, control_ticks=CONTROL_TICKS)
        self.bench.advance()
        self.ticks += 1
        if self.ticks % RUNNER_TICKS == 0:
            self.pose = self._read()
        if self.ticks % TRACE_TICKS == 0:
            self._write(phase, rpm)

    def phase(self, phase, duration_s, rpm=0.0, degrees=0.0, *, tracking=False, spin=False, check=None):
        ticks = max(0, round(duration_s / PHYSICS_DT))
        for _ in range(ticks):
            self.advance(phase, rpm(self.pose, _ * PHYSICS_DT) if callable(rpm) else rpm, degrees, tracking, spin)
            if check is not None and self.ticks % RUNNER_TICKS == 0:
                result = check(self.pose)
                if result:
                    return result
        return None

    def finish(self, terminal):
        self.pose = self._read()
        self._write(terminal, 0.0)
        metrics = dict(final_x_mm=round(self.pose.x_mm, 6), final_y_mm=round(self.pose.y_mm, 6),
                       final_yaw_deg=round(self.pose.yaw_deg, 6))
        if self.out_y_mm is not None:
            metrics["out_y_mm"] = round(self.out_y_mm, 6)
        if self.out_max_abs_y_mm is not None:
            metrics["out_max_abs_y_mm"] = round(self.out_max_abs_y_mm, 6)
        return metrics


def timed(motion, plan, cap):
    def check(pose):
        if abs(math.remainder(pose.yaw_deg, 360)) > plan["max_yaw_deg"]:
            return f"方位上限 {plan['max_yaw_deg']:g}° で停止"
        if math.hypot(pose.x_mm, pose.y_mm) > (plan["max_travel_m"] + .10) * 1000:
            return "移動範囲の上限で停止"
        return None

    spin_mode = False
    speed_cap = 3 * cap * MM_PER_RPM_S / 1000
    motion_origin = motion.pose
    last_sample = motion.seconds

    def observed(pose):
        # Use position increments near the ODOM rate for the host speed bound.
        nonlocal motion_origin, last_sample
        elapsed = motion.seconds - last_sample
        if elapsed >= .020 - 1e-9:
            speed = math.hypot(pose.x_mm - motion_origin.x_mm, pose.y_mm - motion_origin.y_mm) / (1000 * elapsed)
            motion_origin, last_sample = pose, motion.seconds
            if speed > speed_cap:
                return "並進速度の上限で停止"
        return check(pose)

    for phase in _timed_phases(plan):
        kind = phase["kind"]
        # Rest keeps the previous mode so an existing spin → rest plan is unchanged;
        # steer/drive leave spin mode so a map sweep can translate after turning.
        if kind == "spin":
            spin_mode = True
        elif kind in ("steer", "drive", "spin_mode_dwell"):
            spin_mode = False
        stop = motion.phase(kind, phase["seconds"], phase["rpm"], phase["deg"],
                            tracking=kind in {"drive", "steer", "spin"}, spin=spin_mode, check=observed)
        if stop:
            return stop
    return None


def distance(motion, plan):
    trial, = plan["trials"]
    rpm = trial["wheel_rpm"] / DISTANCE_RPM_SCALE
    leg_mm = trial["leg_m"] * 1000
    limit = Limits(front_stop_m=.6, max_rpm=trial["wheel_rpm"])
    lead_mm = limit.stop_lead_m * 1000
    nominal_s = leg_mm / (rpm * MM_PER_RPM_S)
    hold = trial["hold"]
    motion.yaw_feedback.set_hold(hold["kp"], hold["ki"], hold["max_ratio"], hold["tau_s"])

    def guard(pose):
        if abs(pose.yaw_deg) > limit.yaw_deg:
            return f"方位上限 {limit.yaw_deg:g}° で停止"
        if abs(pose.y_mm) > limit.lateral_m * 1000:
            return "横偏差の上限で停止"
        if not -limit.overrun_m * 1000 <= pose.x_mm <= leg_mm + limit.overrun_m * 1000:
            return "移動範囲の上限で停止"
        return None

    for name, target, command in (("out", leg_mm - lead_mm, rpm), ("back", lead_mm, -rpm)):
        stop = motion.phase(f"{name}_setup", plan["dwell_s"], check=guard)
        if stop:
            return stop
        motion.phase(f"{name}_neutral", DISTANCE_NEUTRAL_S)

        def check(pose):
            if name == "out":
                motion.out_max_abs_y_mm = max(motion.out_max_abs_y_mm or 0.0, abs(pose.y_mm))
            done = pose.x_mm >= target if name == "out" else pose.x_mm <= target
            return guard(pose) or ("target" if done else None)

        def demand(pose, elapsed):
            remaining_mm = target - pose.x_mm if command > 0 else pose.x_mm - target
            return math.copysign(distance_rpm(trial["wheel_rpm"], elapsed, remaining_mm / 1000)
                                 / DISTANCE_RPM_SCALE, command)

        ramped = trial.get("soft_start_stop", False)
        extra_s = ramp_timeout_allowance(trial["wheel_rpm"]) if ramped else 0
        leg_stop = motion.phase(name, nominal_s + 6 + extra_s,
                                demand if ramped else command, tracking=True, check=check)
        if leg_stop != "target":
            return leg_stop or "距離脚の制限時間に到達"
        if name == "out":
            motion.out_y_mm = motion.pose.y_mm
    return motion.phase("dwell_back", plan["dwell_s"], check=guard)


def main():
    request, usd, library, output = map(Path, sys.argv[1:])
    args = json.loads(request.read_text(encoding="utf-8"))
    plan = args["plan"]
    steer_offset_deg = _validate_steer_offset(args.get("steer_offset_deg"))
    chassis_only = args.get("body", "").strip() == "上半身なし"
    if args["mode"] == "timed":
        floor_size = max(3.0, 2 * (plan["max_travel_m"] + .65))
    else:
        floor_size = 2 * (plan["trials"][0]["leg_m"] + 1)
    app = start_app(cpu_threads=2)
    try:
        with open_bench(usd, library, initial_steer_deg=0, physics_dt=PHYSICS_DT, floor_size=floor_size, friction=args.get("friction"),
                        arm=ChassisOnly() if chassis_only else None) as bench:
            with (output / "simulation-trace.csv").open("w", encoding="utf-8", newline="") as stream:
                trace = csv.writer(stream)
                trace.writerow(CSV_FIELDS)
                motion = BenchMotion(bench, library, trace, steer_offset_deg=steer_offset_deg)
                try:
                    stop = timed(motion, plan, args["wheel_cap_rpm"]) if args["mode"] == "timed" else distance(motion, plan)
                    metrics = motion.finish("guard_stop" if stop else "complete")
                    seconds = motion.seconds
                finally:
                    motion.close()
        summary = dict(metrics=metrics, duration_s=round(seconds, 6), stop=stop,
                       chassis_only=chassis_only, physics_step_ms=PHYSICS_DT * 1000,
                       usd_sha256=sha256(usd.read_bytes()).hexdigest(),
                       firmware_sha256=sha256(library.read_bytes()).hexdigest())
        (output / "physx-output.json").write_text(json.dumps(summary, allow_nan=False), encoding="utf-8")
    except Exception:
        traceback.print_exc()
        raise
    finally:
        app.close()


if __name__ == "__main__":
    main()
