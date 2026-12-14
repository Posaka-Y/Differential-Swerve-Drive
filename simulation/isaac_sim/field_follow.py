"""Simulation-only replay of the field host clock with synthesized F405 and wheel feedback."""

import ctypes as ct
import json
import math
from collections import deque

import numpy as np
from curve_validation import ARMS, f405_pose
from field_alignment import FRONT, MODULES, PACKAGE, WHEEL_SIGNS
from figure_eight_steer import Bridge
from path_planner import V_PER_RPM, plan_from_dict
from trajectory_follower import TrajectoryFollower, TrajectoryStop


class Host:
    """The same host bridge, drive signs, follower, wheel cap and 20 ms segment as on the rig."""

    def __init__(self, stack, spec, arm, bridge):
        path = plan_from_dict(spec["trajectory"])
        self.follower = TrajectoryFollower(path, spec["trajectory"]["follower"] | ARMS[arm])
        self.cap = path.constraints.wheel_max_rpm
        self.max_xy = spec["max_travel_m"] + 0.10
        self.max_yaw = spec["max_yaw_deg"]
        self.timeout = spec["steps"][1]["seconds"]
        self.lib = bridge.lib
        self.lib.rc_parallel_targets.argtypes = [
            ct.c_void_p,
            ct.c_float,
            ct.c_float,
            ct.c_uint32,
            ct.c_uint32,
            ct.POINTER(ct.c_float),
            ct.c_float,
            ct.POINTER(ct.c_float),
        ]
        self.lib.rc_parallel_targets.restype = ct.c_int
        self.ctx = self.lib.rc_create(1)
        if not self.ctx:
            raise ValueError("invalid RC context")
        stack.callback(self.lib.rc_destroy, self.ctx)
        self.lib.rc_set_module_angles(self.ctx, (ct.c_float * 3)(*MODULES))
        self.lib.rc_seed(self.ctx, (ct.c_float * 3)(0.0, 0.0, 0.0))
        self.status = {"reason": "running", "motion_s": 0.0, "arm": arm}
        self.out = (ct.c_float * 12)()
        self.ref = []

    def update(self, t, dt, estimate, speed, state, fault):
        f = self.follower
        pose = f405_pose(estimate)
        if not t:
            f.start(pose)
        active = self.status["reason"] == "running"
        error = None
        if fault or not np.isfinite([*estimate, speed]).all():
            error = "odom_fault"
        elif math.hypot(*estimate[:2]) / 1000 > self.max_xy:
            error = "profile_travel"
        elif abs(math.remainder(pose.yaw_deg, 360)) > self.max_yaw:
            error = "profile_yaw"
        elif speed > 3 * self.cap * V_PER_RPM:
            error = "profile_speed"
        elif active and t >= self.timeout:
            error = "profile_timeout"
        if active and not error:
            try:
                twist = f.update(t, pose)
            except TrajectoryStop as exc:
                error = str(exc)
                self.status["guard_phase"] = float(f._phase_s)
            else:
                self.ref.append([t, f._phase_s])
                if f.done:
                    hold = f._in_tol_since_s is not None and t - f._in_tol_since_s >= f.cfg["end_settle_s"]
                    self.status.update(
                        reason="settled" if hold else "timeout",
                        motion_s=t,
                        terminal_error_mm=f.last["pos_err_mm"],
                    )
        if error:
            if active:
                self.status.update(reason=error, motion_s=t)
            else:
                self.status.setdefault("rest_fault", error)
        feedback = (ct.c_float * 6)(*(state[:, 0] - FRONT), *(state[:, 2] * WHEEL_SIGNS))
        if self.status["reason"] == "running":
            ok = self.lib.rc_targets(self.ctx, *twist, feedback, dt, self.out)
        else:
            ok = self.lib.rc_parallel_targets(self.ctx, 0.0, 0.0, 1, 7, feedback, dt, self.out)
        if ok != 1:
            raise ValueError("RC bridge rejected simulated state")
        values = np.ctypeslib.as_array(self.out).reshape(3, 4).copy()
        values[:, 0] += FRONT
        values[:, 3] *= WHEEL_SIGNS * min(1.0, self.cap / max(1.0, float(np.max(abs(values[:, 3])))))
        return np.round(values, 3)


class FeedbackRun:
    def __init__(self, stack, lanes, root, frames):
        self.hosts = []
        self.ticks = {}
        count = len(lanes)
        self.delays = np.array([row["params"]["delay_ms"] for row in lanes])
        self.commands = np.zeros((frames + 1 + int(max(self.delays)), count, 3, 4), dtype=np.float32)
        self.commands[:, :, :, 0] = FRONT
        bridges = {}
        for i, lane in enumerate(lanes):
            name = lane["name"]
            lib = "substep.so" if name.startswith("cross") else "standard.so"
            if lib not in bridges:
                bridges[lib] = Bridge(PACKAGE / lib)
            spec = json.loads((root / (name + ".json")).read_text())
            if "tune" in lane:
                from control_cases import controller_spec

                if name not in ("cross17", "cross20") or lane["arm"] != "current":
                    raise ValueError("controller screen requires a reference crossing plan")
                spec = controller_spec(spec, lane["tune"], lane["mirrored"])
            self.hosts.append(Host(stack, spec, lane["arm"], bridges[lib]))
            if "tune" in lane:
                self.hosts[-1].status["arm"] = lane["setting"]
            if "period_ms" in lane:
                clock = np.arange(0, frames + 30, lane["period_ms"])
            else:
                clock = np.load(root / (name + "-ticks.npy"), allow_pickle=False)
            if clock[0] != 0 or min(np.diff(clock)) < 1 or max(np.diff(clock)) > 30:
                raise ValueError("invalid recorded command clock")
            ticks = clock.tolist()
            while ticks[-1] < frames:
                ticks.append(ticks[-1] + round(float(np.median(np.diff(clock)))))
            for prev, now, nxt in zip([-14] + ticks, ticks, ticks[1:]):
                self.ticks.setdefault(now, []).append((i, (now - prev) * 0.001, nxt - now))
        self.status = [h.status for h in self.hosts]
        # Simulate stale-but-valid samples separately from the command delay.
        self.pose_lag = [lane.get("pose_lag_ms", 0) for lane in lanes]
        self.wheel_lag = [lane.get("wheel_lag_ms", 0) for lane in lanes]
        if not set(self.pose_lag) <= {0, 10, 20} or not set(self.wheel_lag) <= {0, 20}:
            raise ValueError("observation lag must be a supported sensor period multiple")
        self.pose_history = deque(maxlen=3)
        self.wheel_history = deque(maxlen=2)

    def step(self, tick, target, odom, feedback):
        if tick % 10 == 0:
            self.pose_history.appendleft((odom.pose.copy(), odom.speeds_mps()))
        if tick % 20 == 0:
            self.wheel_history.appendleft(feedback.copy())
        for i, dt, steps in self.ticks.get(tick, []):
            estimate, speed = self.pose_history[min(self.pose_lag[i] // 10, len(self.pose_history) - 1)]
            state = self.wheel_history[min(self.wheel_lag[i] // 20, len(self.wheel_history) - 1)]
            q = self.hosts[i].update(tick * 0.001, dt, estimate[i], speed[i], state[i], odom.fault[i])
            begin = tick + self.delays[i]
            seg = self.commands[begin : begin + steps, i]
            elapsed = np.arange(len(seg))[:, None] * 0.001
            u = np.minimum(0.02, elapsed)
            seg[:] = q
            seg[:, :, 0] += q[:, 1] * u + q[:, 2] * u * u * 0.5
            seg[:, :, 1] += q[:, 2] * u
            seg[20:, :, 1:3] = 0
        target[:] = self.commands[tick]

    def all_finished(self, tick):
        return all(s["reason"] != "running" and tick >= s["motion_s"] * 1000 + 3000 for s in self.status)
