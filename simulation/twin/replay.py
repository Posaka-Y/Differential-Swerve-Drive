"""Offline 30 rpm cross-cycle replay. Build central_firmware target twin_replay first."""

import argparse
import ctypes as ct
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DRIVE = json.loads((ROOT / "config/robot_constants.json").read_text())["drive"]
RPM = 60 / (2 * np.pi)
SPEED = 30 / RPM * DRIVE["wheel_radius_m"]
DEFAULTS = {
    "inertia_scale": 1.0,
    "friction_scale": 1.0,
    "odom_scale_out": 1.0,
    "odom_scale_back": 1.0,
    "odom_delay_ms": 0.0,
    "drive_delay_ms": 0.0,
    "imu_delay_ms": 0.0,
    "noise_scale": 1.0,
    "gyro_bias": 0.0,
    "gyro_scale": 1.0,
    "odom_scale_y": 1.0,
}


def lifted():
    """Match tests/lifted_axis.h rounding and order, in motor-mode rpm and raw current."""
    axes = json.loads(
        (ROOT / "simulation/isaac_sim/float_calibration/parameters.json").read_text()
    )["axes"]
    values = {}
    for i in ("1", "2", "3"):
        for axis, friction in (
            ("steer", "kinetic_friction"),
            ("plant", "positive_friction"),
        ):
            coef = axes[axis][i]
            prefix = ("drive" if axis == "plant" else axis) + i + "_"
            values[prefix + "inertia"] = round(coef["inertia"], 3)
            values[prefix + "viscosity"] = round(coef["viscosity"], 3)
            values[prefix + "friction"] = round(coef[friction])
            values[prefix + "lag_ticks"] = round(coef["current_lag_ticks"], 2)
        values["cross_inertia" + i] = round(axes["steer"][i]["cross_inertia"], 3)
    return values


LIFTED = lifted()
DEFAULTS.update(LIFTED)


def profile(elapsed, direction, x):
    # tools/tape_cycle.Plan, with phase transitions fixed to the recorded clock.
    ramp = SPEED / 0.25
    leg = 0.8 / SPEED + ramp
    if elapsed >= leg:
        return 0.0
    edge = min(elapsed, leg - elapsed)
    v = min(SPEED, 0.25 * edge)
    d = 0.5 * v * edge if edge < ramp else SPEED * (edge - 0.5 * ramp)
    if elapsed > leg / 2:
        d = 0.8 - d
    target = d if direction > 0 else 0.8 - d
    return direction * max(0.0, min(SPEED, v + 2 * direction * (target - x)))


def library(path):
    lib = ct.CDLL(str(path.resolve()))
    lib.twin_create.argtypes = [np.ctypeslib.ndpointer(np.float32, shape=(3,))]
    lib.twin_create.restype = ct.c_void_p
    lib.twin_destroy.argtypes = [ct.c_void_p]
    lib.twin_destroy.restype = None
    lib.twin_step.argtypes = [
        ct.c_void_p,
        ct.c_double,
        ct.c_double,
        ct.c_double,
        np.ctypeslib.ndpointer(np.float64, shape=(3, 9), flags="C"),
        np.ctypeslib.ndpointer(np.float64, shape=(20, 3, 8), flags="C"),
    ]
    return lib


def quant(x, step):
    return np.round(x / step) * step


def simulate(a, meta, lib, p, closed, seed):
    phase = a["phase"]
    cmd = a["cmd_twist"].copy()
    # /trial/sample in V3 records only vx for this longitudinal plan.
    for axis in (1, 2):
        if np.isnan(cmd[:, axis]).all():
            cmd[:, axis] = 0.0
    if (
        meta.get(
            "gyro_frame", "imu_link" if meta.get("source") == "real" else "base_link"
        )
        == "imu_link"
    ):
        a = dict(a, gyro_z=-a["gyro_z"], accel=a["accel"][:, ::-1])
    if (
        not np.isfinite(cmd).all()
        or np.any(cmd[:, 1:])
        or np.max(abs(cmd[:, 0])) > SPEED * (1 if closed else 2) + 1e-6
    ):
        raise ValueError("requires finite longitudinal commands up to 60 rpm (closed 30)")
    pos = np.asarray(meta["position_deg"], np.float32)
    front = np.asarray(meta["front_local_deg"])
    signs = meta.get("wheel_sign", meta.get("wheel_sign_observed_forward"))
    if list(signs) != [1, -1, -1] or list(front) != [-60, 60, 0]:
        raise ValueError("requires DEV4 polarity mask 1 and V3 bridge module order")
    # Preserve every host packet, regularize dispatch jitter, retain sensor gaps.
    t0 = np.median(a["cmd_t"] - 0.02 * np.arange(len(cmd)))
    times = t0 + 0.02 * np.arange(len(cmd))
    if max(abs(times - a["cmd_t"])) > 0.1:
        raise ValueError("host stream is not continuous at 50 Hz")
    out = {
        k: a[k] for k in ("phase", "drive_t", "odom_t", "imu_t", "scan_t", "cross_t")
    }
    out.update(
        cmd_t=times,
        cmd_twist=cmd,
        drive_us=np.rint((a["drive_t"] - t0 + 1.045) * 1e6).astype(np.int64),
    )
    start = {k: times[phase == k][0] for k in ("out", "back")}
    n = max(
        len(cmd),
        int(
            np.ceil(
                (max(out[k][-1] for k in ("drive_t", "odom_t", "imu_t")) - t0) / 0.02
            )
        )
        + 1,
    )
    samples = np.empty((n, 20, 3, 8))
    twist = np.zeros((n * 20, 3))
    odom = np.zeros_like(twist)
    theta = np.deg2rad(pos)
    radius = DRIVE["module_radius_m"]
    # Least squares of paired x/y velocities at the three module centres.
    matrix = np.tile(np.eye(2, 3), (3, 1))
    matrix[::2, 2] = -radius * np.sin(theta)
    matrix[1::2, 2] = radius * np.cos(theta)
    inv = np.linalg.pinv(matrix)
    delay = round(p["odom_delay_ms"])
    ot = np.rint((out["odom_t"] - t0) * 1000).astype(int)
    rng = np.random.default_rng(seed)

    def index(stream):
        ms = (out[stream + "_t"] - t0) * 1000 - p[stream + "_delay_ms"]
        return np.clip(np.rint(ms).astype(int), 0, len(twist) - 1)

    def noise(stream, key, bias=False):
        t = out[stream + "_t"]
        data = a[key][(t > start["out"] - 2.5) & (t < start["out"] - 0.1)]
        data = data[np.isfinite(data).all(axis=tuple(range(1, data.ndim)))]
        if not len(data):
            raise ValueError("missing stationary samples for " + key)
        return (rng.choice(data, len(t)) - (0 if bias else data.mean(axis=0))) * p[
            "noise_scale"
        ]

    # Receipt timestamps are separate from source stamps. Transport delay
    # affects the host feedback loop, not the physical acquisition time.
    for stream in ("drive", "imu", "odom"):
        key = stream + "_log_ns"
        if key in a:
            out[key] = a[key]
    receipt = ot
    if "odom_log_ns" in out:
        receipt = np.maximum(
            ot,
            np.rint(((out["odom_log_ns"] - meta["t0_ns"]) * 1e-9 - t0) * 1000).astype(
                int
            ),
        )
    pose_noise = noise("odom", "odom_pose")
    yaw = 0.0
    loads = np.array([p[k] for k in LIFTED], dtype=np.float64).reshape(3, 9)
    ctx = lib.twin_create(pos)
    if not ctx:
        raise RuntimeError("V3 initialization failed")
    x = np.zeros(n * 20 + 1)
    try:
        for i, block in enumerate(samples):
            j = 20 * i
            if closed and i < len(cmd) and phase[i] in start:
                idx = np.searchsorted(receipt, j, side="right") - 1
                if idx < 0:
                    raise ValueError("no odometry before motion")
                xhat = quant(x[max(0, ot[idx] - delay)] + pose_noise[idx, 0], 0.0001)
                cmd[i, 0] = profile(
                    times[i] - start[phase[i]], 1 if phase[i] == "out" else -1, xhat
                )
            vx = cmd[i, 0] if i < len(cmd) else 0.0
            if not lib.twin_step(
                ctx, vx, p["inertia_scale"], p["friction_scale"], loads, block
            ):
                raise RuntimeError(f"V3 inhibited at tick {j}")
            angle = np.deg2rad(block[:, :, 6] - front)
            speed = block[:, :, 7] * signs * DRIVE["wheel_radius_m"] / RPM
            vel = np.stack((speed * np.cos(angle), speed * np.sin(angle)), axis=2)
            v = twist[j : j + 20] = vel.reshape(20, 6) @ inv.T
            obs = odom[j : j + 20]
            obs[:] = v
            obs[:, 0] *= np.where(
                v[:, 0] >= 0, p["odom_scale_out"], p["odom_scale_back"]
            )
            obs[:, 1] *= p["odom_scale_y"]
            h = yaw + np.cumsum(obs[:, 2]) * 0.001
            yaw = h[-1]
            x[j + 1 : j + 21] = (
                x[j] + np.cumsum(obs[:, 0] * np.cos(h) - obs[:, 1] * np.sin(h)) * 0.001
            )
    finally:
        lib.twin_destroy(ctx)

    d = samples.reshape(-1, 3, 8)[index("drive")]
    out["current_cmd_raw"] = d[:, :, 2:4]
    out["current"] = np.full_like(out["current_cmd_raw"], np.nan)
    out["wheel_cmd_rad_s"] = d[:, :, 5] / RPM
    turns = np.round((a["steer_rad"][0] - np.deg2rad(front)) / (2 * np.pi)) * 2 * np.pi
    out["steer_cmd_rad"] = np.deg2rad(d[:, :, 4]) + turns
    out["steer_rad"] = (
        quant(np.deg2rad(d[:, :, 0]) + noise("drive", "steer_rad"), 2 * np.pi / 4096)
        + turns
    )
    out["wheel_rad_s"] = (
        quant(d[:, :, 1] + noise("drive", "wheel_rad_s") * RPM, 0.001) / RPM
    )

    def pose(v):
        yaw = np.cumsum(v[:, 2]) * 0.001
        xy = np.cumsum((v[:, 0] + 1j * v[:, 1]) * np.exp(1j * yaw)) * 0.001
        return np.vstack((np.zeros(3), np.column_stack((xy.real, xy.imag, yaw))[:-1]))

    o = index("odom")
    out["floor_pose"] = pose(twist)[np.clip(ot, 0, len(twist) - 1)]
    out["odom_pose"] = quant(
        pose(odom)[o] + pose_noise, [0.0001, 0.0001, np.deg2rad(0.001)]
    )
    integral = np.cumsum(odom, axis=0)
    avg = (integral[o] - integral[np.maximum(0, o - 10)]) / 10
    out["odom_twist"] = quant(
        avg + noise("odom", "odom_twist"), [0.0005, 0.001, np.deg2rad(0.01)]
    )
    u = index("imu")
    if "gyro_bias" not in p:
        stationary = (out["imu_t"] > start["out"] - 2.5) & (
            out["imu_t"] < start["out"] - 0.1
        )
        p["gyro_bias"] = float(np.nanmean(a["gyro_z"][stationary]))
    out["gyro_z"] = quant(
        twist[u, 2] * p["gyro_scale"] + noise("imu", "gyro_z") + p["gyro_bias"],
        np.deg2rad(0.01),
    )
    out["accel"] = quant(
        (twist[u, :2] - twist[np.maximum(u - 10, 0), :2]) * 100
        + noise("imu", "accel", True),
        0.001,
    )
    for k in ("scan", "cross"):
        out[k] = np.full_like(a[k], np.nan, dtype=float)
    return out


def sensor_parameters(path):
    pars = json.loads(path.read_text())["parameters"]
    result = {}
    for k, entry in pars.items():
        value = entry["value"]
        if value is None or entry.get("status") == "unidentifiable":
            continue
        if k in ("gyro_delay", "drive_delay", "odom_delay"):
            result[k.replace("gyro", "imu") + "_ms"] = value * 1000
        elif k == "odom_scale_x":
            result.update(odom_scale_out=value, odom_scale_back=value)
        elif k in DEFAULTS:
            result[k] = value
    return result


def write_mcap(source, dest, a, origin):
    """Borrow only ROS definitions. Never copy hardware metadata or raw messages."""
    from mcap.reader import make_reader
    from mcap_ros2.writer import Writer

    with source.open("rb") as f:
        summary = make_reader(f).get_summary()
        schemas = {
            c.topic: summary.schemas[c.schema_id] for c in summary.channels.values()
        }
    topics = {
        "cmd": "/trial/sample",
        "drive": "/state/drive",
        "odom": "/odom",
        "imu": "/imu/data_raw",
    }
    with dest.open("xb") as f, Writer(f) as writer:
        definitions = {
            k: writer.register_msgdef(schemas[v].name, schemas[v].data.decode())
            for k, v in topics.items()
        }
        for t, k, i in sorted(
            (ts, stream, idx)
            for stream in topics
            for idx, ts in enumerate(a[stream + "_t"])
        ):
            ns = origin + round(t * 1e9)
            sec, nsec = divmod(ns, 10**9)
            header = {
                "stamp": {"sec": int(sec), "nanosec": int(nsec)},
                "frame_id": "base_link",
            }
            if k == "cmd":
                m = {
                    "data": json.dumps(
                        {
                            "phase": str(a["phase"][i]),
                            "vx": float(a["cmd_twist"][i, 0]),
                            "source": "sim",
                        }
                    )
                }
            elif k == "drive":
                m = {
                    "header": header,
                    "central_time_us": int(a["drive_us"][i]),
                    "steer_rad": a["steer_rad"][i].tolist(),
                    "wheel_rad_s": a["wheel_rad_s"][i].tolist(),
                    "motor_current_a": [float("nan")] * 3,
                }
            elif k == "odom":
                header["frame_id"] = "odom"
                x, y, h = a["odom_pose"][i]
                vx, vy, w = a["odom_twist"][i]
                m = {
                    "header": header,
                    "child_frame_id": "base_link",
                    "pose": {
                        "pose": {
                            "position": {"x": x, "y": y},
                            "orientation": {"z": np.sin(h / 2), "w": np.cos(h / 2)},
                        }
                    },
                    "twist": {
                        "twist": {"linear": {"x": vx, "y": vy}, "angular": {"z": w}}
                    },
                }
            else:
                x, y = a["accel"][i]
                m = {
                    "header": header,
                    "linear_acceleration": {"x": x, "y": y},
                    "angular_velocity": {"z": a["gyro_z"][i]},
                    "orientation_covariance": [-1.0] + [0.0] * 8,
                }
            writer.write_message(
                topics[k],
                definitions[k],
                m,
                log_time=int(a[k + "_log_ns"][i]) if k + "_log_ns" in a else int(ns),
                publish_time=int(ns),
                sequence=i,
            )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run", type=Path)
    ap.add_argument("-o", type=Path, required=True)
    ap.add_argument("--params", type=Path)
    ap.add_argument("--sensors", type=Path)
    ap.add_argument(
        "--mcap", type=Path, help="original MCAP supplying schemas for output run.mcap"
    )
    ap.add_argument("--closed", action="store_true")
    ap.add_argument("--seed", type=int, default=4)
    ap.add_argument("--lib", type=Path, default=ROOT / "tmp/host/sil/libtwin_replay.so")
    args = ap.parse_args()
    p = DEFAULTS.copy()
    del p["gyro_bias"]
    sensors = args.sensors or args.run.with_name("sensors.json")
    if sensors.exists() or args.sensors:
        p.update(sensor_parameters(sensors))
    if args.params:
        for k, v in json.loads(args.params.read_text())["parameters"].items():
            p[k] = float(v["value"])
    for k, v in p.items():
        if (
            k not in DEFAULTS
            or not np.isfinite(v)
            or (v < 0 and k != "gyro_bias" and not k.startswith("cross_inertia"))
            or (k.endswith("_inertia") and v <= 0)
            or (k.endswith("_lag_ticks") and v < 1)
            or (v == 0 and k in ("inertia_scale", "odom_scale_out", "odom_scale_back"))
        ):
            raise ValueError(f"invalid parameter {k}={v}")
    meta = json.loads(args.run.with_suffix(".json").read_text())
    with np.load(args.run) as data:
        out = simulate(dict(data), meta, library(args.lib), p, args.closed, args.seed)
    path = args.o if args.o.suffix == ".npz" else args.o / "run.npz"
    if path.resolve() == args.run.resolve():
        raise ValueError("output would overwrite input")
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **out)
    info = {
        k: meta[k]
        for k in (
            "position_deg",
            "front_local_deg",
            "sha256",
            "t0_ns",
            "constants_sha256",
        )
        if k in meta
    }
    info.update(
        source="sim",
        input_firmware=meta.get("firmware", {}),
        wheel_sign=[1, -1, -1],
        unavailable=["cross", "scan", "current"],
        model="V3 lifted_axis",
        closed=args.closed,
        parameters=p,
        seed=args.seed,
        gaps=meta.get("gaps", {}),
        polarity_mask=1,
        floor_t="odom_t",
        gyro_frame="base_link",
    )
    if args.mcap:
        write_mcap(args.mcap, path.with_suffix(".mcap"), out, meta["t0_ns"])
    path.with_suffix(".json").write_text(json.dumps(info, indent=2) + "\n")


if __name__ == "__main__":
    main()
