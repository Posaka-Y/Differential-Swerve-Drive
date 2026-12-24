"""Night of 25 Dec. Measured departure expressed in the first applied reference frame."""

import ctypes as ct
import itertools
import math
from pathlib import Path

import numpy as np
from night25_data import R6, e
from trench_lidar import Pose

CURRENT = (2, 1.0, 1.0, 6.0, 40)
ROUTES = ("standard", "cap", "fast")
AXES = ((2, 4), (1.0, 0.9, 0.8), (1.0, 0.9, 1.1), (6.0, 5.0, 7.0), (40, 20, 30))
GROUPS = {
    "steering": [{"play": p} for p in (0.15, 0.35, 0.65)]
    + [{"friction": f} for f in (1.5, 3, 5)],
    "tire": [{"lateral": k} for k in (2, 4, 8)]
    + [{"tau": t} for t in (0.005, 0.015, 0.03)],
    "mount": [
        {f"{key}{i}": v}
        for key, limit in [("toe", 2.0), ("radius", 0.015)]
        for i in range(3)
        for v in (-limit, -limit / 2, limit / 2, limit)
    ],
    "sensor": [{"imu": k} for k in (5, 10, 20)] + [{"map": k} for k in (20, 40, 60)],
    "power": [{"rpm": k} for k in (8000, 10000, 12000)],
}


def combinations(ranked):
    # A single setting or the combined setting for each chosen family.
    for choices in itertools.product(*[[{}] + g for g in ranked]):
        if sum(map(bool, choices)) >= 2:
            yield {k: v for d in choices for k, v in d.items()}


class Plant(e.Plant):
    def __init__(self, d, params, control, record=False):
        self.params = params
        self.record = record
        self.seconds = d["seconds"]
        self.x0, self.y_start, self.theta = d["pose"]
        self.history = []
        self.frames = []
        self.refs = []
        ff, steer, kp, self.kp_yaw, self.lead = control
        super().__init__(ff, steer, "base", d["initial"])
        p = params.get
        vals = [
            p("play", 0),
            p("friction", 1),
            p("lateral", 6),
            p("tau", 0),
            *(p(f"{k}{i}", 0) for k in ("toe", "radius") for i in range(3)),
            d["volts"],
            p("rpm", 0),
            kp,
        ]
        self.lib.load_sensitivity.argtypes = [ct.c_void_p, ct.POINTER(ct.c_double)]
        if not self.lib.load_sensitivity(self.plant, (ct.c_double * 13)(*vals)):
            self.lib.load_destroy(self.plant)
            raise ValueError("physical inputs")

    def setup(self, laser):
        h = laser.home
        self.home = complex(h.x, h.y)
        laser.home = Pose(h.x - self.x0, h.y - self.y_start, h.yaw + self.theta)
        laser.goal_home = h

    def transform(self, ms, y):
        c, s = math.cos(self.theta), math.sin(self.theta)
        x, b = y[0], y[1]
        y[0], y[1], y[2] = (
            self.x0 + c * x - s * b,
            self.y_start + s * x + c * b,
            y[2] + self.theta,
        )
        self.history.append((y[0], y[1], y[2], y[5]))

    def feedback(self, ms, u, laser, status):
        ix = max(0, len(self.history) - 1 - self.params.get("imu", 0) // 5)
        u[2], u[5] = self.history[ix][2:]
        # Keep the raw scan history at the true pose. Delay publication only.
        if not ms:
            self.frame = laser.plan.frame
        laser.plan.frame = self.frame
        laser.update(ms, u[:3], status)
        self.frame = laser.plan.frame
        self.frames.append(self.frame)
        laser.plan.frame = self.frames[
            max(0, len(self.frames) - 1 - self.params.get("map", 0) // 10)
        ]

    def tick(self, plant, ctx, us, u, y):
        result = super().tick(plant, ctx, us, u, y)
        self.refs.append(y[11])
        return result

    def summarize(self, z, stops):
        a = self.y[40 : self.count]
        x = a[::5]
        cmd = x[:, :, 3] + np.round(x[:, :, 16] * 4096 / 360) * 360 / 4096
        obs = a[np.maximum(0, np.arange(len(x)) * 5 - 3), :, 16]
        t = np.arange(len(x)) * 5000.0
        lag = [e.w.register(t, b[:, 0], t, b[:, 2])[1] for b in x.transpose(1, 0, 2)]
        diff = np.degrees(np.angle(np.exp(1j * z[::2, 17])))
        i = abs(diff).argmax()
        refs = np.unwrap(self.refs[8::2])
        self.row = {
            "yaw": abs(diff[i]),
            "position": 1000 * max(self.position_samples[::2]),
            "lag": np.median(lag),
            "steer95": np.median(np.percentile(abs(cmd - obs), 95, axis=0)),
            "correction": np.degrees(refs[i] - refs[0]),
            "peak": diff[i],
            "start": diff[0],
            "rotation": diff[i] - diff[0] + np.degrees(refs[i] - refs[0]),
            "jump": np.degrees(abs(np.diff(refs)).max()),
        }
        if self.record:
            self.track = self.home - z[:, 1] - 1j * z[:, 2]


def simulate(d, params, control=None, record=False):
    r5 = d["name"] == "223812"
    e.v3_field_lab.LIB = Path("tmp/r5.so") if r5 else R6
    b = Plant(d, params, control or ((2, 1, 1, 3.5, 40) if r5 else CURRENT), record)
    try:
        result = e.tr.trial(
            (d["route"], f"both{b.lead}", 0, False, 5),
            b,
            initial=d["initial"],
            experiment=b,
        )
        if not result["updates"]:
            raise ValueError("no localization")
        if record:
            return b.track
        return b.row | result
    finally:
        b.lib.load_destroy(b.plant)
