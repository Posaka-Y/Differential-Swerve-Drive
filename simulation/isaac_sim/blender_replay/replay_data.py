"""Build verified, device-free animation channels from logged poses, wheel and ball samples."""

import argparse
import json
import math
import sys
import xml.etree.ElementTree as ET
from hashlib import sha256
from pathlib import Path

import numpy as np
from scipy.integrate import cumulative_trapezoid
from scipy.spatial.transform import Rotation

SIM = Path(__file__).resolve().parents[1]
ROOT = SIM.parents[1]
sys.path[:0] = [str(SIM), str(ROOT / "tools/linux")]
from drive import DEFAULT_URDF, LOWERED_LIDAR_ASSET, STEER_RATIO
from lab_translation_odometry import COUNTS_PER_RAD
from odom_roller_contact import JOINTS
from path_planner import plan_from_dict
from upper_motion import UpperBody, load_limit_profile

NIGHT = ROOT / "tmp/straight-f405-lab-20261219-night"
OPENING = ROOT / "tmp/four-ball-entry/integration-six-repeat"
BASE_Z = 0.0338
MAPPING = [2, 1, 3]  # Log IDs 1/2/3 correspond to the CAD modules 2/1/3.


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def channels(frames, pose, arm, spin, rolling, passive):
    """Roll angles about wheel positive axes. Gear motion is explanatory, from the reported ratios."""
    result = {
        "root": pose,
        "link": arm[:, 0],
        "z_link": arm[:, 1],
        "r_link": arm[:, 2],
        "gripper_link": arm[:, 3],
    }
    for j, module in enumerate(MAPPING):
        steer = f"steering_link_{module}"
        wheel = f"wheel_link_{module}"
        phi = np.unwrap(rolling[:, j] - frames[wheel]["rolling_zero"])
        phi -= math.tau * np.round(phi[0] / math.tau)
        result[steer] = phi * frames[steer]["sign"]
        result[wheel] = spin[:, j]
        # The upper and lower bevel gears have opposite local Z axes.
        result[f"bevel_top_link_{module}"] = -spin[:, j] / 4
        result[f"bevel_bottom_link_{module}"] = -spin[:, j] / 4
        result[f"top_gear_link_{module}"] = -(phi - spin[:, j] / 4) / STEER_RATIO
        result[f"bottom_gear_link_{module}"] = (
            -(phi + spin[:, j] / 4) / STEER_RATIO * (-1 if module == 1 else 1)
        )
    for j, key in enumerate(JOINTS):
        result[key] = passive[:, j]
    return result


def drive_data(out, source, batch, lane_id, name):
    base = source / "batches" / batch
    batch_cfg = read(base.with_suffix(".json"))
    lane = batch_cfg["lanes"][lane_id]
    score = read(base.with_suffix(".result.json"))
    row = score["rows"][lane_id]
    pin = digest(source / "control-contract.json")
    assert batch_cfg["contract"] == pin and batch_cfg.get("gyro_hz", 50) == 1000
    assert score["trace_sha256"] == digest(base.with_suffix(".npz"))
    assert row["valid"] and row["case"] == lane["case"] and row["setting"] == lane["setting"]
    with np.load(base.with_suffix(".npz"), allow_pickle=False) as data:
        a = data["trace"][lane_id]
        meta = json.loads(str(data["meta"]))
        assert meta["gyro_hz"] == 1000 and not meta["failed"][lane_id]
        gyro = data["gyro_z_rad_s"][lane_id]
        integrated = np.degrees(np.cumsum(gyro[:-1], dtype=np.float64) * 0.001)
        np.testing.assert_allclose(integrated[9::10], a[1:, 6], atol=2e-5)
    t = a[:, 0]
    np.testing.assert_allclose(np.diff(t), 0.01)
    pose = np.column_stack((a[:, 1:3] / 1000, np.full(len(a), BASE_Z), np.radians(a[:, 3] + 90)))
    q = np.array(lane["fixed_upper_deg_mm"]) * [math.pi / 180, 0.001, 0.001, 0.001]
    arm = np.tile(q, (len(a), 1))
    # Undo field_lab's feedback offset before rotating the visible wheel modules.
    toe = np.array([lane["params"][f"toe{i}"] for i in (1, 2, 3)])
    rolling = np.deg2rad(a[:, 10:13] - [-60, 60, 0] + [-90, 90, 90] + toe)
    spin = cumulative_trapezoid(a[:, 13:16] * math.tau / 60, t, axis=0, initial=0)
    passive = a[:, 7:10] / COUNTS_PER_RAD
    cfg = read(base.parent / "inputs/cross20.json")
    tr = plan_from_dict(cfg["trajectory"])
    plan = np.array([(p.x_m, p.y_m) for p in (tr.sample(x) for x in np.linspace(0, tr.duration_s, 1201))])
    if lane["mirrored"]:
        plan[:, 1] *= -1
    speed = np.linalg.norm(a[10:, 1:3] - a[:-10, 1:3], axis=1) / 100
    speed = np.interp(t, t[5:-5], speed)
    if row["finished"]:
        mask = (t >= row["motion_s"] + 2.1) & (t < row["motion_s"] + 2.9)
        np.testing.assert_allclose(np.linalg.norm(np.median(a[mask, 1:3], axis=0)), row["truth_end_mm"])
    record = {
        "contract": pin,
        "batch": batch,
        "lane": lane_id,
        "gyro_hz": meta["gyro_hz"],
        "lane_input": lane,
        "trace_sha256": score["trace_sha256"],
        "score": row,
    }
    frames = read(out / "meshes/drive.json")
    links = channels(frames, pose, arm, spin, rolling, passive)
    np.savez_compressed(out / f"{name}.npz", t=t, speed=speed, plan=plan, **links)
    (out / f"{name}.json").write_text(json.dumps(record, indent=2))
    print(
        name,
        batch,
        lane_id,
        row["reason"],
        "end mm",
        row.get("truth_end_mm"),
        "steering deg/s",
        round(np.max(np.abs(np.diff(a[:, 10:13], axis=0))) * 100, 2),
    )
    return lane


def arm_from_tip(robot, base, tip, active):
    """Invert the two linear slides in the turning frame, then recover its azimuth.

    The log stores the centre of the ball at the cup. Return the same point through
    the project's forward kinematics as an independent check on every source sample.
    """
    mount = ET.parse(DEFAULT_URDF).find("./joint[@name='vortex_catcher_mount']/origin")
    ball = np.r_[np.fromstring(mount.get("xyz"), sep=" ") + [0.109 - 0.0325, 0, 0], 1.0]
    q = np.tile(np.array([np.deg2rad(-200.0), 0.199999, 0.18, 0.0]), (len(base), 1))
    rel = tip[active] - base[active, :3]
    rot = Rotation.from_euler("z", base[active, 3:4])
    inv = np.linalg.inv(robot.origins[0] @ robot.origins[1])
    xyz = rot.inv().apply(rel) @ inv[:3, :3].T + inv[:3, 3]

    def cup(z, r):
        return (inv @ robot.world([0.0, z, r, 0.0])["r_link_3"] @ ball)[:3]

    p = cup(0.0, 0.0)
    z, r = cup(1.0, 0.0) - p, cup(0.0, 1.0) - p
    u = (xyz[:, 2] - p[2]) / z[2]
    v = p[:2] + u[:, None] * z[:2]
    w = r[:2] - r[2] * z[:2] / z[2]
    b = v @ w
    c = (v * v).sum(1) - (xyz[:, :2] ** 2).sum(1)
    # Only the positive arm radius lies in this mechanism's travel.
    radius = (-b + np.sqrt(b * b - (w @ w) * c)) / (w @ w)
    xy = v + radius[:, None] * w
    angle = np.arctan2(xyz[:, 1], xyz[:, 0]) - np.arctan2(xy[:, 1], xy[:, 0])
    q[active, 0] = -np.mod(-angle, math.tau)
    q[active, 1] = u - r[2] * radius / z[2]
    q[active, 2] = radius
    back = (
        rot.apply(np.array([(robot.world(x)["r_link_3"] @ ball)[:3] for x in q[active]])) + base[active, :3]
    )
    error = np.linalg.norm(back - tip[active], axis=1)
    if (
        np.max(error) > 1e-6
        or np.any(q[:, :3] < robot.limits[:, 0] - 1e-6)
        or np.any(q[:, :3] > robot.limits[:, 1] + 1e-6)
    ):
        raise ValueError("tool pose does not match the recorded arm")
    print("Tip FK", len(error), "samples; max error mm", error.max() * 1000, "ranges", q.min(0), q.max(0))
    return q, float(error.max())


def planned_wheels(frames, pose, t):
    """Opening logs contain no wheel telemetry. Illustrate pure rolling at each module."""
    xy = np.gradient(pose[:, :2], t, axis=0)
    vel = Rotation.from_euler("z", pose[:, 3:4]).inv().apply(np.c_[xy, np.zeros(len(t))])[:, :2]
    omega = np.gradient(pose[:, 3], t)
    rolling, spin = [], []
    for module in MAPPING:
        x, y = frames[f"steering_link_{module}"]["pivot"][:2]
        local = vel + omega[:, None] * [-y, x]
        good = np.linalg.norm(local, axis=1) > 0.001
        bearing = np.unwrap(np.arctan2(local[good, 1], local[good, 0]), period=np.pi)
        angle = np.interp(t, t[good], bearing)
        speed = local[:, 0] * np.cos(angle) + local[:, 1] * np.sin(angle)
        rolling.append(angle)
        spin.append(cumulative_trapezoid(speed / 0.034, t, initial=0))
    rolls = np.column_stack((-vel[:, 0] - 0.2 * omega, -vel[:, 1] - 0.08 * omega, -vel[:, 1] + 0.08 * omega))
    return (
        np.column_stack(spin),
        np.column_stack(rolling),
        cumulative_trapezoid(rolls / 0.029, t, axis=0, initial=0),
    )


def opening_data(out, path):
    frames = read(out / "meshes/opening.json")
    summary = read(path / "summary.json")
    assert summary["success"] and summary["same_stage"] and len(summary["releases"]) == 4
    profile = load_limit_profile(SIM / "upper_limits_2026-11-28.json", DEFAULT_URDF, LOWERED_LIDAR_ASSET)
    robot = UpperBody(DEFAULT_URDF, {"limit_profile": profile})
    rows = [json.loads(line) for line in (path / "trace.jsonl").read_text().splitlines()]
    rows = list({x["t_s"]: x for x in rows}.values())
    t = np.array([x["t_s"] for x in rows])
    assert np.all(np.diff(t) > 0) and np.max(np.diff(t)) < 0.020001
    pose = np.array([x["pose"] for x in rows])
    base = np.column_stack((pose[:, :2], np.full(len(t), BASE_Z), np.unwrap(np.deg2rad(pose[:, 2]))))
    balls = np.array([[x["balls"][f"Red{n:02d}"] for n in range(1, 16)] for x in rows])
    basket = np.array([x["basket"] for x in rows])
    tip = np.array([x["tip_m"] or [np.nan] * 3 for x in rows])
    active = np.isfinite(tip[:, 0])
    arm, max_error = arm_from_tip(robot, base, tip, active)
    held = np.array([int(x["held"][3:]) if x["held"] else 0 for x in rows])
    stored = np.array([len(x["stored"]) for x in rows])
    ii = np.flatnonzero(held)
    held_error = np.linalg.norm(balls[ii, held[ii] - 1] - tip[ii], axis=1)
    assert max(held_error) < 0.005
    assert rows[-1]["stored"] == ["Red04", "Red09", "Red10", "Red11"]
    for name, end in summary["final_basket_local_xyz_m"].items():
        xyz = Rotation.from_quat(basket[-1, 3:]).inv().apply(balls[-1, int(name[3:]) - 1] - basket[-1, :3])
        np.testing.assert_allclose(xyz, end, atol=1e-6)
    links = channels(frames, base, arm, *planned_wheels(frames, base, t))
    np.savez_compressed(
        out / "opening.npz", t=t, balls=balls, basket=basket, held=held, stored=stored, **links
    )
    report = {
        "trace_sha256": digest(path / "trace.jsonl"),
        "source_count": len(t),
        "tip_max_m": max_error,
        "held_max_m": float(held_error.max()),
        "stored": rows[-1]["stored"],
        "releases": summary["releases"],
        "notes": summary["motion"],
        "duration_s": summary["simulated_s"],
    }
    (out / "opening.json").write_text(json.dumps(report, indent=2))
    print("Opening", len(t), "frames, max holding offset mm", max(held_error) * 1000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--night", type=Path, default=NIGHT)
    parser.add_argument("--opening", type=Path, default=OPENING)
    args = parser.parse_args()
    opening_data(args.work, args.opening)
    base = drive_data(args.work, args.night, "search-000", 8, "reference")
    tuned = drive_data(args.work, args.night, "search-001", 8, "tuned")
    drive_data(args.work, args.night, "search-001", 1, "offset")
    assert base["setting"] == "repeat" and tuned["setting"] == "t6" and base["tune"]["kp_xy"] == 2
    assert base | {"setting": "t6", "tune": base["tune"] | {"kp_xy": 5.0}} == tuned


if __name__ == "__main__":
    main()
