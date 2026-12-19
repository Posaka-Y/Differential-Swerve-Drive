"""Controller-only experiments on cross20. No device changes or embedded controller selection."""

import hashlib
import json
import math
from copy import deepcopy
from pathlib import Path
from random import Random

PHYSICS = Path(__file__).with_name("control_screen_physics.json")
PHYSICS_SHA256 = "2c722e900e8c66ea90f48f20bf07d4061ac3e0be7c12b2fef8e0996d206e8acd"
PLAN_SHA256 = "c4d125d4703002478c3b4e36468c1509db92adcc9fea263855f36c29d591770a"
SPACE = {
    "kp_xy": (2.0, 5.0, 0.25),
    "kp_yaw": (2.0, 3.5, 0.25),
    "lead_time_s": (0.025, 0.065, 0.005),
    "kv_accel_ff_s": (0.0, 0.035, 0.005),
    "kd_end_s": (0.0, 0.12, 0.02),
}
REFERENCE = {"kp_xy": 2.0, "kp_yaw": 2.5, "lead_time_s": 0.055, "kv_accel_ff_s": 0.015, "kd_end_s": 0.0}
# Preserve the prior study's reproduction requirement for 176/177. Neither is in this search.
SEEDS = [
    {"kp_xy": 3.0},
    {"kp_xy": 4.0},
    {"lead_time_s": 0.035},
    {"kv_accel_ff_s": 0.0},
    {"kp_yaw": 3.0},
    {"kd_end_s": 0.06},
    {"kp_xy": 5.0},
    {"kp_xy": 3.5, "lead_time_s": 0.04, "kv_accel_ff_s": 0.01},
]


def controller_spec(plan, gains, mirror=False):
    """Only vary the listed gains. The native cap, slowdown and all stop checks stay pinned."""
    if set(gains) != set(REFERENCE) or type(mirror) is not bool:
        raise ValueError("unexpected controller or direction")
    for key, value in gains.items():
        low, high, _ = SPACE[key]
        if type(value) not in (float, int) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"out-of-range {key}")
    spec = deepcopy(plan)
    follower = spec["trajectory"]["follower"]
    if any(follower.get(k, 0.0) != v for k, v in REFERENCE.items()):
        raise ValueError("reference controller changed")
    follower.update(gains)
    if mirror:
        for point in spec["trajectory"]["waypoints"]:
            point["y_m"] = -point["y_m"]
            point["yaw_deg"] = -point["yaw_deg"]
    return spec


def model():
    content = PHYSICS.read_bytes()
    if hashlib.sha256(content).hexdigest() != PHYSICS_SHA256:
        raise ValueError("reference physics changed")
    return json.loads(content)


def scenario(name, changes=None, *, mirror=False, **timing):
    return dict(case=name, params=model() | (changes or {}), mirrored=mirror, **timing)


def training_cases():
    return [
        scenario("reference"),
        scenario("aligned", {"toe1": 0.0, "toe2": 0.0, "toe3": 0.0}),
        scenario("grip35", {"friction": 0.35}, mirror=True),
        scenario("grip60", {"friction": 0.60}, pose_lag_ms=10),
        scenario("delay", {"delay_ms": 20}, period_ms=15, mirror=True),
        scenario(
            "shift",
            {"friction": 0.4, "radius_m": 0.0333, "toe1": 1.0, "toe2": 0.8, "toe3": 3.1, "delay_ms": 8},
            mirror=True,
            wheel_lag_ms=20,
            chassis_load={"mass_scale": 1.06, "dx_mm": 10.0, "dy_mm": -10.0},
        ),
    ]


def validation_cases(seed, block):
    """One paired panel: six new physical conditions in both directions, never used by Optuna."""
    rng = Random(f"control-screen-v1:{seed}:{block}")
    cases = []
    for i in range(6):
        # Stress ranges, not a probability model of the real floor or payload.
        params = {
            "friction": round(rng.uniform(0.31, 0.62), 4),
            "delay_ms": rng.randint(7, 20),
            "toe1": round(rng.uniform(-0.8, 2.0), 2),
            "toe2": round(rng.uniform(-1.0, 1.5), 2),
            "toe3": round(rng.uniform(-1.0, 4.0), 2),
            "radius_m": round(rng.uniform(0.0328, 0.034), 5),
            "torque_scale": round(rng.uniform(0.96, 1.12), 3),
        }
        load = {
            "mass_scale": round(rng.uniform(0.94, 1.08), 3),
            "dx_mm": rng.randint(-12, 12),
            "dy_mm": rng.randint(-12, 12),
        }
        timing = {
            "pose_lag_ms": rng.choice([0, 10, 20]),
            "wheel_lag_ms": rng.choice([0, 20]),
            "chassis_load": load,
        }
        if i % 3:
            timing["period_ms"] = rng.choice([12, 13, 14, 15, 16])
        for mirror in (False, True):
            cases.append(scenario(f"b{block}-{i}-" + ("R" if mirror else "L"), params, mirror=mirror, **timing))
    return cases


def layout(cases, controllers, rotation):
    """Rotate the settings through the same physical lane slots without changing the case."""
    if len(cases) * len(controllers) > 48 or not controllers or not cases:
        raise ValueError("bad batch size")
    if len({c["case"] for c in cases}) != len(cases):
        raise ValueError("non-unique paired cases")
    arms = list(controllers.items())
    lanes = []
    for j, case in enumerate(cases):
        for offset in range(len(arms)):
            name, tune = arms[(offset + rotation + j) % len(arms)]
            lanes.append(dict(**case, name="cross20", setting=name, tune=tune, arm="current"))
    return lanes
