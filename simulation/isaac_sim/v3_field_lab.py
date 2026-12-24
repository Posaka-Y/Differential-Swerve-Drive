"""One GPU batch. Adapt the controller interfaces in this worker only, retaining field_lab.run."""

import argparse
import ctypes as ct
import itertools
import json
import math
import subprocess
import sys
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import field_follow
import field_lab
import numpy as np
from control_cases import REFERENCE, controller_spec
from curve_validation import f405_pose
from drive import DRIVE_RATIO, REPO, STEER_RATIO
from field_alignment import DATA, MODULES
from path_planner import V_PER_RPM, plan_from_dict
from trajectory_follower import parse_config

LIB = REPO / "central_firmware/build/host/sil/libdsd_v3_sim.so"
START_US = 40000 + 500  # 40 ms scheduling margin and a fixed +0.5 ms clock error.
Vec = ct.c_float * 3
Raw = ct.c_int16 * 6


def data_root(root):
    if root is None:
        git = subprocess.check_output(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=REPO, text=True
        ).strip()
        root = DATA
        if not root.is_dir():
            root = Path(git).parent / root.relative_to(REPO)
    if (root / "sim-real-lab").is_dir():
        root = root / "sim-real-lab/20261213-field"
    if not (root / "night-inputs").is_dir():
        raise ValueError("--data-root must contain index.json and night-inputs/")
    return root.resolve()


def library():
    lib = ct.CDLL(str(LIB))
    p, t, f = ct.c_void_p, ct.c_uint64, ct.c_float
    lib.v3_sim_create.argtypes = [Vec] + [f] * 9
    lib.v3_sim_create.restype = p
    lib.v3_sim_configure_feedback.argtypes = [p, ct.c_uint, ct.c_uint]
    lib.v3_sim_configure_lead.argtypes = [p, ct.c_uint, ct.c_int]
    lib.v3_sim_destroy.argtypes = [p]
    lib.v3_sim_destroy.restype = None
    lib.v3_sim_arm_and_seed.argtypes = [p, t, Vec]
    lib.v3_sim_push_chunk.argtypes = [p, t, ct.c_uint32, t, ct.POINTER(f), ct.c_int]
    lib.v3_sim_wheel_sample.argtypes = [p, Vec, Vec]
    lib.v3_sim_wheel_sample.restype = None
    lib.v3_sim_step_1ms.argtypes = [p, t] + [f] * 6 + [Vec, Vec, Vec, Raw, Vec]
    return lib


def chunk(plan, sent_ms):
    """60 ms horizon refreshed every 20 ms. Match position and velocity at both ends."""
    data = []
    start = sent_ms * 1000
    end = round(plan.duration_s * 1e6)
    knots = [start + j * 20000 for j in range(4)]
    # End the moving polynomial exactly at the stop. Interpolating across it
    # creates a short reverse velocity and a spurious steer-rate spike.
    if start < end < knots[-1]:
        knots = [k for k in knots if k < end][:2] + [end, start + 60000]
    a = plan.sample(start / 1e6)
    for left, right in itertools.pairwise(knots):
        b = plan.sample(plan.duration_s if right >= end else right / 1e6)
        dt = (right - left) / 1e6
        data.append(right - left)
        for x, v, y, w in ((a.x_m, a.vx_mps, b.x_m, b.vx_mps), (a.y_m, a.vy_mps, b.y_m, b.vy_mps)):
            dv = (y - x) / dt - v
            data.extend((x, v, (6 * dv - 2 * (w - v)) / dt, (6 * (w - v) - 12 * dv) / dt**2))
        data.extend((math.radians(a.yaw_deg), a.omega_rad_s, a.alpha_rad_s2))
        a = b
    return (ct.c_float * len(data))(*data)


class V3:
    def __init__(self, stack, lib, lane, spec):
        self.night = lane.get("night_gains")
        if self.night:
            self.samples = []
            self.steering = deque(maxlen=4)
            lib.v3_lab_gains.argtypes = [ct.c_void_p, ct.c_float, ct.c_float]
            lib.v3_lab_errors.argtypes = [ct.c_void_p, ct.c_uint64, ct.POINTER(ct.c_double)]
        self.spec = spec
        tr = spec["trajectory"]
        self.plan = plan_from_dict(tr)
        self.cfg = parse_config(tr["follower"], self.plan)
        self.delay = lane["params"]["delay_ms"]
        if (
            not 0 <= self.delay <= 40
            or lane.get("pose_lag_ms", 0) not in (0, 10, 20)
            or lane.get("wheel_lag_ms", 0) not in (0, 20)
        ):
            raise ValueError("unsupported transport or feedback timing")
        self.lib = lib
        g = lane["tune"]
        self.cap = self.plan.constraints.wheel_max_rpm
        self.lidar = None
        self.ctx = lib.v3_sim_create(
            Vec(*MODULES),
            g["kp_xy"],
            g["kp_yaw"],
            g["max_corr_v"],
            g["max_corr_omega"],
            # Archived lanes predate explicit derivative gains and taper.
            g.get("kd_xy", .15),
            g.get("kd_yaw", .08),
            g.get("feedback_taper_mps", .2),
            g["drive_accel_ff_gain"],
            self.cap,
        )
        if not self.ctx:
            raise ValueError("invalid V3 configuration")
        stack.callback(lib.v3_sim_destroy, self.ctx)
        if "trench" in lane:
            from trench_night_plan import LocalPlan
            self.plan = LocalPlan(lane)
            if lane.get("lidar"):
                from trench_lidar import LaserFeedback
                self.lidar = LaserFeedback(self.plan, lane)
            self.cfg = dict(self.cfg, max_pos_err_m=.060, max_yaw_err_deg=5.,
                            end_pos_tol_m=.030, end_yaw_tol_deg=2.)
            self.spec = dict(spec, max_travel_m=6., max_yaw_deg=5.,
                             steps=[{}, {"seconds": self.plan.duration_s + 2.5}])
            if not lib.v3_sim_configure_lead(self.ctx, lane.get("lead_ms", 0), lane.get("map_feedback", False)):
                raise ValueError("invalid lead")
            if not lib.v3_sim_configure_feedback(self.ctx, lane["preview_ms"], lane.get("pose_lag_ms", 0)):
                raise ValueError("invalid preview")
        self.raw, self.cmd = Raw(), Vec()
        self.status = {"reason": "running", "motion_s": 0.0, "arm": lane["setting"]}
        self.ref = []
        self.packets = deque()
        self.in_tol = self.end = None
        self.pose = self.twist = (0.0, 0.0, 0.0)

    def observe(self, tick, estimate, speed, fault):
        t = tick / 1000
        p = f405_pose(estimate)
        if not tick:
            self.origin = p
        o = self.origin
        dx, dy = (p.x_mm - o.x_mm) / 1000, (p.y_mm - o.y_mm) / 1000
        c, s = math.cos(math.radians(o.yaw_deg)), math.sin(math.radians(o.yaw_deg))
        pose = (c * dx + s * dy, c * dy - s * dx, math.radians(p.yaw_deg - o.yaw_deg))
        vx, vy, omega = ((x - y) * 100 for x, y in zip(pose, self.pose))
        c, s = math.cos(pose[2]), math.sin(pose[2])
        self.twist = (c * vx + s * vy, c * vy - s * vx, omega)
        self.pose = pose
        if self.lidar is not None:
            self.lidar.update(tick, pose, self.status)
        reason = None
        if fault or not all(map(math.isfinite, (*pose, speed))):
            reason = "odom_fault"
        elif math.hypot(p.x_mm, p.y_mm) / 1000 > self.spec["max_travel_m"] + 0.1:
            reason = "profile_travel"
        elif abs(math.remainder(p.yaw_deg, 360)) > self.spec["max_yaw_deg"]:
            reason = "profile_yaw"
        elif speed > 3 * self.cap * V_PER_RPM:
            reason = "profile_speed"
        if self.status["reason"] != "running":
            if reason:
                self.status.setdefault("rest_fault", reason)
            return
        phase = min(self.plan.duration_s, max(0, (tick * 1000 - START_US) / 1e6))
        r = self.plan.sample(phase)
        err = math.hypot(r.x_m - pose[0], r.y_m - pose[1])
        yaw = abs(math.remainder(r.yaw_deg - math.degrees(pose[2]), 360))
        if self.lidar is not None:
            self.status["guard_mm"] = max(self.status.get("guard_mm", 0.), err*1000)
            self.status["guard_deg"] = max(self.status.get("guard_deg", 0.), yaw)
        cfg = self.cfg
        self.ref.append([t, phase])
        if not reason:
            if t >= self.spec["steps"][1]["seconds"]:
                reason = "profile_timeout"
            elif err > cfg["max_pos_err_m"] or yaw > cfg["max_yaw_err_deg"]:
                reason = "tracking_guard"
            elif phase >= self.plan.duration_s:
                if self.end is None:
                    self.end = t
                slow = (
                    cfg["end_speed_tol_mps"] is None or math.hypot(*self.twist[:2]) <= cfg["end_speed_tol_mps"]
                )
                if err <= cfg["end_pos_tol_m"] and yaw <= cfg["end_yaw_tol_deg"] and slow:
                    if self.in_tol is None:
                        self.in_tol = t
                else:
                    self.in_tol = None
                if self.in_tol is not None and t - self.in_tol >= cfg["end_settle_s"]:
                    reason = "settled"
                elif t - self.end >= cfg["settle_timeout_s"]:
                    reason = "timeout"
        if reason:
            self.status.update(reason=reason, motion_s=t, terminal_error_mm=err * 1000)

    def step(self, tick, state, held):
        lib, ctx = self.lib, self.ctx
        steer = Vec(*state[:, 0])
        if not tick and not lib.v3_sim_arm_and_seed(ctx, 0, steer):
            raise RuntimeError("V3 arm failed")
        if self.night:
            if not tick and not lib.v3_lab_gains(ctx, *self.night):
                raise ValueError("Lab gains")
            self.steering.append(state[:, 0].copy())
        if tick % 20 == 0:
            lib.v3_sim_wheel_sample(ctx, Vec(*held[:, 0]), Vec(*held[:, 2]))
            self.packets.append((tick, chunk(self.plan, tick)))
        if self.packets and self.packets[0][0] + self.delay == tick:
            sent, data = self.packets.popleft()
            if not lib.v3_sim_push_chunk(
                ctx, tick * 1000, sent // 20 + 1, sent * 1000 + START_US, data, len(data) // 12
            ):
                raise RuntimeError(f"chunk rejected at {tick} ms")
        sv, v = state[:, 1] / STEER_RATIO, state[:, 2] / DRIVE_RATIO
        a, b = Vec(*np.rint(19 * (sv + v))), Vec(*np.rint(19 * (sv - v)))
        if not lib.v3_sim_step_1ms(ctx, tick * 1000, *self.pose, *self.twist, steer, a, b, self.raw, self.cmd):
            self.raw, self.cmd = Raw(), Vec()
            if self.status["reason"] == "running":
                self.status.update(reason="firmware_stop", motion_s=tick / 1000)
            else:
                self.status["rest_fault"] = "firmware_stop"
        elif self.night and tick >= 45 and tick % 5 == 0 and tick <= self.plan.duration_s*1000+40:
            err = (ct.c_double * 5)()
            if not lib.v3_lab_errors(ctx, tick*1000, err):
                raise ValueError("applied reference")
            self.samples.append([*err[:2], *abs(np.array(err[2:])-self.steering[0])])
            if tick % 100 == 0 or tick+5 > self.plan.duration_s*1000+40:
                a = np.asarray(self.samples)
                self.status.update(yaw=float(a[1::2,0].max()), position=float(a[1::2,1].max()),
                                   steer95=float(np.median(np.percentile(a[:,2:],95,axis=0))))


LegacyRun = field_follow.FeedbackRun


class MixedRun:
    all_finished = LegacyRun.all_finished

    def __init__(self, stack, lanes, root, frames):
        self.lanes = lanes
        if any(row["arch"] not in ("legacy", "v3") for row in lanes):
            raise ValueError("unknown lane architecture")
        self.indices = [i for i, row in enumerate(lanes) if row["arch"] == "legacy"]
        self.hosts = [None] * len(lanes)
        self.v3 = {}
        self.poses, self.wheels = deque(maxlen=3), deque(maxlen=2)
        if self.indices:
            self.legacy = LegacyRun(stack, [lanes[i] for i in self.indices], root, frames)
            for i, host in zip(self.indices, self.legacy.hosts, strict=True):
                self.hosts[i] = host
        lib = library()
        plan = json.loads((root / "cross20.json").read_text())
        for i, lane in enumerate(lanes):
            if lane["arch"] == "v3":
                spec = controller_spec(plan, REFERENCE, lane["mirrored"])
                self.hosts[i] = self.v3[i] = V3(stack, lib, lane, spec)
        self.status = [h.status for h in self.hosts]
        self.lasers = {i: h.lidar for i, h in self.v3.items() if h.lidar is not None}

    def step(self, tick, target, odom, feedback):
        if tick % 10 == 0:
            if self.lasers:
                raw = odom.art.get_root_transforms().cpu().numpy().astype(float)
                headings = field_lab.yaw(raw)
                for i, laser in self.lasers.items():
                    laser.sense(tick, raw[i, 0], raw[i, 1], headings[i])
            speeds = odom.speeds_mps()
            self.poses.appendleft((odom.pose.copy(), speeds))
        if tick % 20 == 0:
            self.wheels.appendleft(feedback.copy())
        ids = self.indices
        if ids:
            sub = SimpleNamespace(fault=odom.fault[ids])
            if tick % 10 == 0:
                sub.pose = odom.pose[ids]
                sub.speeds_mps = lambda: speeds[ids]
            legacy = target[ids]
            self.legacy.step(tick, legacy, sub, feedback[ids])
            target[ids] = legacy
        for i, host in self.v3.items():
            lane = self.lanes[i]
            if tick % 10 == 0:
                pose, speed = self.poses[min(len(self.poses) - 1, lane.get("pose_lag_ms", 0) // 10)]
                host.observe(tick, pose[i], speed[i], odom.fault[i])
            if host.status["reason"] in ("running", "settled", "timeout") and not host.status.get("rest_fault"):
                held = self.wheels[min(len(self.wheels) - 1, lane.get("wheel_lag_ms", 0) // 20)]
                host.step(tick, feedback[i], held[i])
                target[i, :, 3] = host.cmd[:]
            else:
                host.raw = Raw()
                target[i, :, 3] = 0


class Gyro1k(field_lab.TranslationOdometry):
    """Compatibility for checkouts whose field_lab still holds the gyro for 20 ticks."""

    def __init__(self, library, view, lanes, stack):
        super().__init__(library, view, lanes, stack)
        self.view = view
        step = self.pose_step
        self.pose_step = lambda h, t, delta, _, rate, init, buf: step(h, t, delta, 1, rate, init, buf)

    def update(self, joints, gyro):
        gyro[:] = self.view.get_root_velocities().cpu().numpy()[:, 5]
        self.yaw_rate = gyro
        super().update(joints, gyro)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("--data-root", type=Path)
    args = parser.parse_args()
    job = json.loads(args.batch.read_text())
    trench = any("trench" in lane for lane in job["lanes"])
    if trench and not all("trench" in l and l["arch"] == "v3" for l in job["lanes"]):
        raise ValueError("expected V3 trench lanes")
    night = trench and all(l.get("night_gains") for l in job["lanes"])
    if night:
        global LIB
        LIB = REPO / "tmp/r6.so"
    if job.get("gyro_hz") != 1000 or not job.get("closed") or job["rig"] != ("rollers" if trench and not night else "stowed_rollers"):
        raise ValueError("expected matching closed-loop rig with 1 kHz gyro")
    root = args.data_root or (Path(job["data_root"]) if job.get("data_root") else None)
    package = data_root(root) / "night-inputs"
    mixed = None

    def feedback_run(*args):
        nonlocal mixed
        mixed = MixedRun(*args)
        return mixed

    class Currents(field_lab.SteeringControl):
        def joint_currents(self, targets, feedback):
            raw = super().joint_currents(targets, feedback)
            if mixed is not None:
                for i, host in mixed.v3.items():
                    if host.ref:  # Use the original drive for all lanes during neutral pre-roll.
                        raw[i] = np.ctypeslib.as_array(host.raw).reshape(3, 2)
            return raw

    odom = field_lab.TranslationOdometry if hasattr(field_lab, "gyro_stride") else Gyro1k
    if trench:
        class CurrentOdometry(odom):
            def __init__(self, library, *args, **kwargs):
                super().__init__(args_batch / "build/libdsd_sim_f405.so", *args, **kwargs)
                self.art = args[0]

        args_batch = args.batch.parent
        odom = CurrentOdometry
    with (
        patch.object(sys, "argv", [sys.argv[0], str(args.batch)]),
        patch.object(field_lab, "PACKAGE", package),
        patch.object(field_follow, "PACKAGE", package),
        patch.object(field_lab, "TranslationOdometry", odom),
        patch.object(field_lab, "SteeringControl", Currents),
        patch.object(field_follow, "FeedbackRun", feedback_run),
    ):
        field_lab.main()


if __name__ == "__main__":
    main()
