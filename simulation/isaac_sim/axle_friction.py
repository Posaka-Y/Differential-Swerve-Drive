"""PhysX articulation friction in joint SI. Configure in memory before sim.reset()."""

import json
import math
from pathlib import Path

if __package__:
    from .drive import (
        DRIVE_RATIO,
        GEAR_EFFICIENCY,
        RPM_PER_RAD_S,
        STEER_RATIO,
        TORQUE_PER_RAW,
    )
else:
    from drive import (
        DRIVE_RATIO,
        GEAR_EFFICIENCY,
        RPM_PER_RAD_S,
        STEER_RATIO,
        TORQUE_PER_RAW,
    )


RATIOS = {"steer": STEER_RATIO, "drive": DRIVE_RATIO}


def raw_to_joint_nm(mode, raw):
    """Signed mode raw: (i1+i2)/2 steer, (i1-i2)/2 drive, before CAD polarity."""
    return raw * (2 * TORQUE_PER_RAW * GEAR_EFFICIENCY / RATIOS[mode])


def float_prior():
    """Flat candidate at nominal torque scale. No added inertia, no extra drag."""
    axes = json.loads(
        (Path(__file__).parent / "float_calibration/parameters.json").read_text()
    )["axes"]
    result = {}
    for mode, key in (("drive", "plant"), ("steer", "steer")):
        gain = raw_to_joint_nm(mode, 1.0)
        ratio = RATIOS[mode]
        for i, p in axes[key].items():
            if mode == "drive":
                kinetic = (p["positive_friction"] + p["negative_friction"]) / 2
            else:
                kinetic = p["kinetic_friction"]
            result[f"{mode}_static_nm{i}"] = gain * max(
                kinetic, p.get("static_friction", kinetic)
            )
            result[f"{mode}_kinetic_nm{i}"] = gain * kinetic
            result[f"{mode}_viscous{i}"] = gain * p["viscosity"] * RPM_PER_RAD_S / ratio
    return result


def coefficients(params, mode, wheel):
    p = params.get("parameters", params)

    def get(key, default=0.0):
        v = p.get(f"{key}{wheel}", p.get(key, default))
        return float(v["value"] if isinstance(v, dict) else v)

    kinetic = get(mode + "_kinetic_nm")
    static = get(mode + "_static_nm", kinetic)
    viscous = get(mode + "_viscous")
    if not (0 <= kinetic <= static < math.inf and 0 <= viscous < math.inf):
        raise ValueError(f"invalid friction for {mode}{wheel}")
    if get("stribeck_rad_s") != 0:
        raise ValueError("PhysX joint friction has no adjustable Stribeck speed")
    if mode == "drive" and (static or viscous) and get("drag_nm"):
        raise ValueError("disable drag_nm when using drive joint friction")
    return static, kinetic, viscous


def set_axis(prim, static, kinetic, viscous):
    from pxr import Sdf

    # Kit 110.3 exposes this multiple-apply schema without a pxr Python wrapper.
    prim.AddAppliedSchema("PhysxJointAxisAPI:angular")
    for name, value in (
        ("staticFrictionEffort", static),
        ("dynamicFrictionEffort", kinetic),
        ("viscousFrictionCoefficient", math.radians(viscous)),
    ):
        prim.CreateAttribute(
            "physxJointAxis:angular:" + name, Sdf.ValueTypeNames.Float, custom=False
        ).Set(value)


def configure(stage, robot_paths, params):
    """Use /World/envs/env_00000/Robot etc., in candidate order, before reset."""
    if isinstance(params, dict):
        params = [params] * len(robot_paths)
    for path, p in zip(robot_paths, params, strict=True):
        for wheel, cad in enumerate((2, 1, 3), 1):  # field_lab mapping
            for mode, label in (("steer", "steering"), ("drive", "wheel")):
                values = coefficients(p, mode, wheel)
                if any(values):
                    prim = stage.GetPrimAtPath(f"{path}/Physics/{label}_link_{cad}")
                    if not prim:
                        raise ValueError(f"missing {label} joint {cad} in {path}")
                    set_axis(prim, *values)


class AxleFriction:
    configure = staticmethod(configure)

    def __init__(self, count, dt, params):
        if count < 1 or dt <= 0:
            raise ValueError("invalid batch or time step")

    def apply(self, efforts, velocity, external=None):
        return efforts  # PhysX solves with contact reactions in the same step.
