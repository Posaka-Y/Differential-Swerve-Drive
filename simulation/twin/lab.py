"""Run 1–48 DEV4 candidates on the stowed Isaac Lab rig."""

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from . import replay

ISAAC = replay.ROOT / "simulation/isaac_sim"


def prepare(run, root, lanes, short, closed, seed):
    meta = json.loads(run.with_suffix(".json").read_text())
    with np.load(run) as data:
        a = dict(data)
    if meta.get("wheel_sign", meta.get("wheel_sign_observed_forward")) != [
        1,
        -1,
        -1,
    ] or meta["front_local_deg"] != [-60, 60, 0]:
        raise ValueError("expected DEV4 calibration mask 1")
    if meta.get("gyro_frame", "imu_link") == "imu_link":
        a.update(gyro_z=-a["gyro_z"], accel=a["accel"][:, ::-1])
    p = replay.DEFAULTS.copy()
    del p["gyro_bias"]
    sensors = run.with_name("sensors.json")
    if sensors.exists():
        p.update(replay.sensor_parameters(sensors))
    cmd = a["cmd_twist"].copy()
    for axis in (1, 2):
        if np.isnan(cmd[:, axis]).all():
            cmd[:, axis] = 0
    if (
        not np.isfinite(cmd).all()
        or cmd[:, 1:].any()
        or max(abs(cmd[:, 0])) > replay.SPEED * (1 if closed else 2) + 1e-6
    ):
        raise ValueError("requires longitudinal commands up to 60 rpm (closed 30)")
    ticks = 0.02 * np.arange(len(cmd))
    times = ticks + np.median(a["cmd_t"] - ticks)
    if max(abs(times - a["cmd_t"])) > 0.1:
        raise ValueError("non-continuous 50 Hz stream")
    phase = a["phase"]
    start = times[phase == "out"][0]
    # Last complete, strictly pre-launch observation, folded around local front.
    prior = np.flatnonzero(
        (a["drive_t"] < a["cmd_t"][phase == "out"][0])
        & np.isfinite(a["steer_rad"]).all(axis=1)
    )
    if not len(prior):
        raise ValueError("no steering sample before launch")
    front = np.array(meta["front_local_deg"])
    initial = front + (np.rad2deg(a["steer_rad"][prior[-1]]) - front + 180) % 360 - 180
    first = max(0, np.searchsorted(times, start - 3)) if short else 0
    if cmd[:first].any():
        raise ValueError("cannot trim nonzero commands")
    t0 = times[first]
    frames = (
        int(
            np.ceil(
                (
                    max(times[-1], *(a[k + "_t"][-1] for k in ("drive", "imu", "odom")))
                    - t0
                )
                * 50
            )
        )
        * 20
        + 20
    )

    def index(k, delay=0):
        return np.clip(
            np.rint(1000 * (a[k + "_t"] - t0) - delay).astype(int), 0, frames
        )

    ids = {k: index(k, p[k + "_delay_ms"]) for k in ("drive", "imu", "odom")}
    ids["floor"] = index("odom")
    receipt = ids["floor"].copy()
    if "odom_log_ns" in a:
        receipt = np.maximum(
            receipt, np.rint((a["odom_log_ns"] - meta["t0_ns"]) * 1e-6 - 1000 * t0)
        )
    rng = np.random.default_rng(seed)
    noise = {}
    for k, key in (
        ("odom", "odom_pose"),
        ("drive", "steer_rad"),
        ("drive", "wheel_rad_s"),
        ("odom", "odom_twist"),
        ("imu", "gyro_z"),
        ("imu", "accel"),
    ):
        t = a[k + "_t"]
        x = a[key][(t > start - 2.5) & (t < start - 0.1)]
        x = x[np.isfinite(x).all(axis=tuple(range(1, x.ndim)))]
        noise[key] = (
            rng.choice(x, len(t)) - (0 if key == "accel" else x.mean(axis=0))
        ) * p["noise_scale"]
        if key == "gyro_z":
            p.setdefault("gyro_bias", float(x.mean()))
    direction = np.zeros(len(cmd))
    elapsed = direction.copy()
    for k, d in (("out", 1), ("back", -1)):
        direction[phase == k] = d
        elapsed[phase == k] = times[phase == k] - times[phase == k][0]
    np.savez(
        root / "schedule.npz",
        vx=cmd[first:, 0],
        direction=direction[first:],
        elapsed=elapsed[first:],
        receipt=receipt,
        noise=noise["odom_pose"][:, 0],
        sample=ids["odom"],
        drive=ids["drive"],
    )
    job = {
        "lanes": lanes,
        "rig": "stowed_rollers",
        "gyro_hz": 1000,
        "closed": True,
        "closed_loop": closed,
        "positions": meta["position_deg"],
        "initial_deg": initial.tolist(),
        "duration_s": frames / 1000,
    }
    (root / "batch.json").write_text(json.dumps(job))
    a.update(
        cmd_t=times,
        cmd_twist=cmd,
        drive_us=np.rint((a["drive_t"] - t0 + 1.045) * 1e6).astype(np.int64),
    )
    return a, meta, p, ids, noise, first


def launch(root):
    if str(ISAAC) not in sys.path:
        sys.path.insert(0, str(ISAAC))
    from simulation_process import run_simulation

    common = subprocess.check_output(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=replay.ROOT,
        text=True,
    ).strip()
    lock = Path(common).parent / ".local/twin/gpu.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    env = dict(
        os.environ,
        OMNI_KIT_ACCEPT_EULA="YES",
        ACCEPT_EULA="Y",
        OPENBLAS_NUM_THREADS="1",
    )
    env.pop("OPENAI_API_KEY", None)
    with lock.open("a") as fd, (root / "worker.log").open("w") as log:
        fcntl.flock(fd, fcntl.LOCK_EX)
        subprocess.run(["nvidia-smi"], check=True)
        start = time.monotonic()
        run_simulation(
            [sys.executable, str(ISAAC / "twin_lab.py"), str(root / "batch.json")],
            timeout=880,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        print("GPU seconds", time.monotonic() - start)


def export(data, i, prepared):
    a, meta, p, ids, noise, first = prepared
    info = json.loads(str(data["info"]))
    if data["failed"][i]:
        raise RuntimeError("V3 inhibited or invalid rotor feedback")
    if info["failed"][i]:
        raise RuntimeError("PhysX pose or F405 fault")
    trace = data["trace"][i]
    d = data["drive"][:, i].astype(float)
    pose = data["odom"][:, i]
    gyro = data["gyro_z_rad_s"][i]
    if not all(np.isfinite(x).all() for x in (trace, d, pose, gyro)):
        raise RuntimeError("non-finite simulation")
    out = {
        k: a[k]
        for k in (
            "phase",
            "cmd_t",
            "drive_t",
            "drive_us",
            "odom_t",
            "imu_t",
            "scan_t",
            "cross_t",
            "drive_log_ns",
            "imu_log_ns",
            "odom_log_ns",
        )
        if k in a
    }
    cmd = a["cmd_twist"].copy()
    cmd[first:, 0] = data["cmd"][:, i]
    out["cmd_twist"] = cmd
    turns = (
        np.round(
            (a["steer_rad"][0] - np.deg2rad(meta["front_local_deg"])) / (2 * np.pi)
        )
        * 2
        * np.pi
    )
    # Match the bag layout [out/back, ID, ms, motor]. The simulation
    # clock is exact and referenced to the first host packet of each leg.
    ticks = data["burst_ticks"].reshape(2, -1)[:, :905]
    burst = data["burst"][:, i].reshape(2, -1, 3, 4).transpose(0, 2, 1, 3)[:, :, :905]
    if burst.shape != (2, 3, 905, 4) or not np.isfinite(burst).all():
        raise RuntimeError("invalid burst")
    quant = replay.quant
    out.update(
        steer_rad=quant(np.deg2rad(d[:, :, 0]) + noise["steer_rad"], 2 * np.pi / 4096)
        + turns,
        wheel_rad_s=quant(d[:, :, 1] + noise["wheel_rad_s"] * replay.RPM, 0.001)
        / replay.RPM,
        steer_cmd_rad=np.deg2rad(d[:, :, 4]) + turns,
        wheel_cmd_rad_s=d[:, :, 5] / replay.RPM,
        current_cmd_raw=d[:, :, 2:4],
        current=data["measured"][:, i],
        burst_t=np.broadcast_to(
            (a["cmd_t"][first] + ticks * 0.001)[:, None, :], burst.shape[:-1]
        ),
        burst_t_error_s=np.zeros(burst.shape[:-1]),
        burst_ms=np.broadcast_to((ticks + 1045)[:, None, :], burst.shape[:-1]),
        burst_cmd_raw=burst[:, :, :, :2],
        burst_cmd_valid=np.isfinite(burst[:, :, :, :2]),
        burst_valid=np.isfinite(burst[:, :, :, 2:]),
        burst_current=burst[:, :, :, 2:],
    )
    if len(data["burst_ticks"]) > 1810:
        out["launch_t"] = a["cmd_t"][first] + data["burst_ticks"].reshape(2, -1) * 0.001
        out["launch_current"] = data["burst"][:, i, :, 2:].reshape(2, -1, 3, 2)
    o = ids["odom"]
    # F405 publishes world pose. Rotate its causal 10 ms difference into base_link.
    delta = (pose[o] - pose[np.maximum(o - 10, 0)]) * 100
    v = (delta[:, 0] + 1j * delta[:, 1]) * np.exp(-1j * pose[o, 2])
    out["odom_twist"] = quant(
        np.column_stack((v.real, v.imag, delta[:, 2])) + noise["odom_twist"],
        [0.0005, 0.001, np.deg2rad(0.01)],
    )
    out["odom_pose"] = quant(
        pose[o] + noise["odom_pose"], [0.0001, 0.0001, np.deg2rad(0.001)]
    )
    floor = trace[:, 1:4] * [0.001, 0.001, np.pi / 180]

    def interp(t, x):
        return np.column_stack([np.interp(t, trace[:, 0] * 1000, col) for col in x.T])

    out["floor_pose"] = interp(ids["floor"], floor)
    u = ids["imu"]
    out["gyro_z"] = quant(
        gyro[u] * p["gyro_scale"] + noise["gyro_z"] + p["gyro_bias"], np.deg2rad(0.01)
    )
    acc = (
        np.diff(floor[:, :2], n=2, axis=0, prepend=np.repeat(floor[:1, :2], 2, axis=0))
        * 1e4
    )
    body = (acc[:, 0] + 1j * acc[:, 1]) * np.exp(-1j * floor[:, 2])
    out["accel"] = quant(
        interp(u, np.column_stack((body.real, body.imag))) + noise["accel"], 0.001
    )
    for k in ("scan", "cross"):
        out[k] = np.full_like(a[k], np.nan, dtype=float)
    if first:
        # Keep the source clock and identical noise draws. No synthetic idle measurements.
        for stream, keys in (
            (
                "drive",
                "drive_us steer_rad wheel_rad_s steer_cmd_rad wheel_cmd_rad_s current_cmd_raw current",
            ),
            ("odom", "odom_pose odom_twist floor_pose"),
            ("imu", "gyro_z accel"),
            ("cmd", "cmd_twist phase"),
        ):
            mask = out[stream + "_t"] >= out["cmd_t"][first]
            for k in [stream + "_t", stream + "_log_ns", *keys.split()]:
                if k in out:
                    out[k] = out[k][mask]
    return out


def lane(candidate, index):
    import re

    if str(ISAAC) not in sys.path:
        sys.path.insert(0, str(ISAAC))
    from field_lab import BASE

    params = {}
    for key, item in candidate.get("parameters", candidate).items():
        if key in ("name", "closed") or (
            key == "round_treads" and "parameters" not in candidate
        ):
            continue
        value = float(item["value"] if isinstance(item, dict) else item)
        if not np.isfinite(value):
            raise ValueError(key)
        if key == "delay_ms":
            if not 0 <= value <= 1000 or value != int(value):
                raise ValueError(key)
            value = int(value)
        if (
            key in ("wheel_armature", "steer_armature", "friction", "lag_ms")
            and value < 0
        ):
            raise ValueError(key)
        if key in ("mass_scale", "radius_m") and value <= 0:
            raise ValueError(key)
        params[key] = value
    load = {
        k: params.pop(k, v)
        for k, v in {"mass_scale": 1, "dx_mm": 0, "dy_mm": 0}.items()
    }
    if (
        not 0.9 <= load["mass_scale"] <= 1.1
        or np.hypot(load["dx_mm"], load["dy_mm"]) > 20
    ):
        raise ValueError("outside field_lab chassis limits")
    extra = params.keys() - BASE.keys()
    if extra:
        for name in extra:
            if name == "adhesion_raw" and 0 <= params[name] <= 1200:
                continue
            if not re.fullmatch(
                r"(?:(?:steer|drive)_(?:static_nm|kinetic_nm|viscous)|stribeck_rad_s)[123]?",
                name,
            ):
                raise ValueError("unknown parameter " + name)
        try:
            from axle_friction import coefficients
        except ImportError as error:
            raise ValueError("axle_friction unavailable") from error
        for mode in ("drive", "steer"):
            for wheel in (1, 2, 3):
                coefficients(params, mode, wheel)
    result = {"index": index, "params": BASE | params}
    if "round_treads" in candidate:
        if not isinstance(candidate["round_treads"], bool):
            raise ValueError("round_treads must be boolean")
        result["round_treads"] = candidate["round_treads"]
    if "closed" in candidate:
        result["closed"] = bool(candidate["closed"])
    if load != {"mass_scale": 1, "dx_mm": 0, "dy_mm": 0}:
        result["chassis_load"] = load
    return result


def evaluate(
    run_path, candidates: list[dict], out, *, short=False, closed=False, seed=4
) -> list[Path | None]:
    run = Path(run_path).resolve()
    root = Path(out).resolve()
    root.mkdir(parents=True, exist_ok=True)
    if not 1 <= len(candidates) <= 48:
        raise ValueError("expected 1–48 candidates")
    paths = []
    results = [None] * len(candidates)

    def fail(i, error):
        paths[i].unlink(missing_ok=True)
        paths[i].with_suffix(".json").write_text(
            json.dumps({"source": "sim", "model": "lab", "error": str(error)})
        )

    lanes, valid = [], []
    for i, c in enumerate(candidates):
        name = c.get("name", f"lane_{i:03d}")
        path = root / name / "run.npz"
        if (
            not name
            or name in (".", "..")
            or Path(name).name != name
            or path in paths
            or path.resolve() == run
        ):
            raise ValueError("invalid or duplicate candidate name")
        path.parent.mkdir(exist_ok=True)
        paths.append(path)
        try:
            lanes.append(lane(c, len(lanes)))
            valid.append(i)
        except (ValueError, TypeError, KeyError) as e:
            fail(i, e)
    if not valid:
        return results
    try:
        prepared = prepare(run, root, lanes, short, closed, seed)
        (root / "batch.npz").unlink(missing_ok=True)
        launch(root)
        with np.load(root / "batch.npz") as batch:
            data = dict(batch)
    except (
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        subprocess.SubprocessError,
    ) as e:
        for i in valid:
            fail(i, e)
        return results
    meta = prepared[1]
    info = {
        k: meta[k]
        for k in (
            "position_deg",
            "front_local_deg",
            "sha256",
            "t0_ns",
            "constants_sha256",
            "gaps",
        )
        if k in meta
    }
    info.update(
        source="sim",
        model="lab",
        input_firmware=meta.get("firmware", {}),
        wheel_sign=[1, -1, -1],
        polarity_mask=1,
        gyro_frame="base_link",
        floor_t="odom_t",
        unavailable=["cross", "scan"],
        current_model="signed raw, delayed and filtered before torque conversion",
        burst_window_ms=[-100, 805],
        burst_reference="leg start, end exclusive",
        closed=closed,
        short=short,
        seed=seed,
        initial_deg=json.loads((root / "batch.json").read_text())["initial_deg"],
    )
    for j, i in enumerate(valid):
        try:
            result = export(data, j, prepared)
            np.savez_compressed(paths[i], **result)
            params = lanes[j]["params"] | lanes[j].get("chassis_load", {})
            paths[i].with_suffix(".json").write_text(
                json.dumps(
                    dict(
                        info,
                        parameters=params,
                        round_treads=lanes[j].get("round_treads", False),
                        closed=lanes[j].get("closed", closed),
                    ),
                    indent=2,
                )
            )
            results[i] = paths[i]
        except (
            OSError,
            ValueError,
            RuntimeError,
            KeyError,
            subprocess.SubprocessError,
        ) as e:
            fail(i, e)
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run", type=Path)
    ap.add_argument("--params", nargs="+", type=Path, required=True)
    ap.add_argument("-o", type=Path, required=True)
    ap.add_argument("--closed", action="store_true")
    ap.add_argument("--short", action="store_true")
    args = ap.parse_args()
    candidates = [
        dict(json.loads(path.read_text()), name=path.stem) for path in args.params
    ]
    paths = evaluate(args.run, candidates, args.o, short=args.short, closed=args.closed)
    print(paths)
    if None in paths:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
