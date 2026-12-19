"""Isolated Isaac worker. field_lab owns the USD, integrator and F405."""

import ctypes as ct
import json
import sys
from pathlib import Path
from unittest.mock import patch

import field_follow
import field_lab as field
import numpy as np
from v3_field_lab import data_root

from simulation.twin import replay


class Manual:
    def __init__(self, stack, lanes, root, frames):
        self.order = np.argsort([lane["index"] for lane in lanes])
        n = len(lanes)
        self.lib = replay.library(replay.ROOT / "tmp/host/sil/libtwin_lab.so")
        self.lib.lab_batch.argtypes = [
            ct.c_int,
            ct.POINTER(ct.c_void_p),
            *(
                np.ctypeslib.ndpointer(dtype=t, flags="C")
                for t in (np.float64, np.float32, np.float32, np.uint8)
            ),
        ]
        self.lib.lab_batch.restype = None
        self.handles = (ct.c_void_p * n)()
        for i in range(n):
            h = self.lib.twin_create(np.array(job["positions"], np.float32))
            if not h:
                raise RuntimeError("V3 startup")
            stack.callback(self.lib.twin_destroy, h)
            self.handles[i] = h
        self.failed = np.zeros(n, np.uint8)
        self.status = [{} for _ in lanes]
        self.hosts = [self] * n
        self.ref = []
        self.raw = np.zeros((n, 3, 4), np.float32)
        self.pose = np.empty((frames + 1, n, 3))
        self.delay = np.array([lane["params"]["delay_ms"] for lane in lanes], int)
        self.history = np.zeros((1 + self.delay.max(), n, 3, 2), np.float32)
        self.indices = np.arange(n)
        with np.load(root / "schedule.npz") as f:
            self.cmd = np.tile(f["vx"][:, None], (1, n))
            self.direction, self.elapsed = f["direction"], f["elapsed"]
            self.receipt, self.noise = f["receipt"], f["noise"]
            self.sample = f["sample"]
            self.due = {}
            for i, tick in enumerate(f["drive"]):
                self.due.setdefault(tick, []).append(i)
            self.drive = np.empty((len(f["drive"]), n, 3, 6), np.float32)
        self.vx = np.zeros(n)
        self.applied = np.zeros((n, 3, 2))
        self.alpha = 1 / (
            1 + np.array([lane["params"]["lag_ms"] for lane in lanes])[:, None, None]
        )
        self.measured = np.empty(self.drive.shape[:-1] + (2,))
        self.burst_ticks = np.concatenate(
            [
                20 * np.flatnonzero(self.direction == d)[0] + np.arange(-100, 805)
                for d in (1, -1)
            ]
        )
        if self.burst_ticks.min() < 0 or self.burst_ticks.max() > frames:
            raise ValueError("incomplete launch windows")
        self.burst_index = {tick: i for i, tick in enumerate(self.burst_ticks)}
        self.burst = np.empty((len(self.burst_ticks), n, 3, 4))

    def step(self, tick, target, odom, feedback):
        if tick % 10000 == 0:
            print("tick", tick, "inhibited", int(self.failed.sum()), flush=True)
        if tick == 0:
            self.origin = odom.pose.copy()
            self.rot = np.exp(-1j * self.origin[:, 2])
        p = odom.pose - self.origin
        xy = (p[:, 0] + 1j * p[:, 1]) * self.rot / 1000
        self.pose[tick] = np.column_stack((xy.real, xy.imag, p[:, 2]))
        if tick % 20 == 0:
            i = tick // 20
            self.vx.fill(0)
            if i < len(self.cmd):
                if job["closed_loop"] and self.direction[i]:
                    k = np.searchsorted(self.receipt, tick, side="right") - 1
                    if k < 0:
                        raise ValueError("missing feedback")
                    x = replay.quant(
                        self.pose[self.sample[k], :, 0] + self.noise[k], 0.0001
                    )
                    self.cmd[i] = [
                        replay.profile(self.elapsed[i], self.direction[i], v) for v in x
                    ]
                self.vx[:] = self.cmd[i]
        self.lib.lab_batch(
            len(self.order), self.handles, self.vx, feedback, self.raw, self.failed
        )
        if tick in self.due:
            self.drive[self.due[tick]] = np.concatenate(
                (feedback[:, :, ::2], self.raw), axis=2
            )
        length = len(self.history)
        self.history[tick % length] = self.raw[:, :, :2]
        self.current = self.history[(tick - self.delay) % length, self.indices]

        # Mirror field_lab's current filter after transport, before torque conversion.
        self.applied += self.alpha * (self.current - self.applied)
        if tick in self.due:
            self.measured[self.due[tick]] = self.applied
        if tick in self.burst_index:
            row = self.burst[self.burst_index[tick]]
            row[:, :, :2] = self.raw[:, :, :2]
            row[:, :, 2:] = self.applied

    def all_finished(self, tick):
        return False


def main():
    global job
    path = Path(sys.argv[1])
    job = json.loads(path.read_text())
    field.PACKAGE = data_root(None) / "night-inputs"
    field.verify_libraries()
    for lane in job["lanes"]:
        lane["params"] = field.BASE | lane["params"]
        lane["fixed_upper_deg_mm"] = [-180, -156, -65, 0]
        lane["name"] = "neutral"

    np.savez(
        path.parent / "neutral.npz",
        initial=np.column_stack((field.FRONT, np.zeros(3))),
        cmd=np.zeros((1, 3, 4)),
    )
    from isaaclab.app import AppLauncher

    app = AppLauncher(headless=True, device="cuda:0").app
    try:

        def create(*args):
            nonlocal manual
            manual = Manual(*args)
            return manual

        manual = None

        class Control(field.SteeringControl):
            def joint_currents(self, targets, feedback):
                return manual.current

        build = field.build_scene

        def build_scene(stage, asset, cases):
            result = build(stage, asset, cases)
            params = [lane["params"] for lane in job["lanes"]]
            if any(set(p) - field.BASE.keys() for p in params):
                from axle_friction import configure

                configure(
                    stage,
                    [f"/World/envs/env_{i:05d}/Robot" for i in range(len(params))],
                    params,
                )
            return result

        with (
            patch.object(field, "build_scene", build_scene),
            patch.object(field_follow, "FeedbackRun", create),
            patch.object(field, "SteeringControl", Control),
            patch.object(field, "PRE", 0),
        ):
            trace, info, extra = field.run(job, path.parent)
        order = manual.order
        np.savez(
            path.with_suffix(".npz"),
            trace=trace,
            info=json.dumps(info),
            drive=manual.drive[:, order],
            measured=manual.measured[:, order],
            burst_ticks=manual.burst_ticks,
            burst=manual.burst[:, order],
            odom=manual.pose[:, order],
            cmd=manual.cmd[:, order],
            failed=manual.failed[order],
            **extra,
        )
        print("completed", info, flush=True)
    finally:
        app.close()


if __name__ == "__main__":
    main()
