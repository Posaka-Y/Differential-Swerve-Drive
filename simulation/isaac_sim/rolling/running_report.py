"""Check motion, identity and carry evidence before exporting the review."""

import argparse
import base64
import json
import math
from pathlib import Path

import numpy as np
from diamond_planner import (
    DRIVE_RATIO,
    RADII,
    RPM_PER_RAD_S,
    STEER_RATIO,
    wheel_vectors,
)
from scipy.interpolate import CubicSpline

from simulation.match_strategy.geometry import LOW

from .approach import ACQUIRE
from .driveby import IDX, NAMES, TARGET, display_name, world
from .sequence import CARRY, DWELL, POS, SPEED

RUNS = (
    "wheels-rgb-red-plane",
    "wheels-rgb-blue-plane",
    "box-rgb-red-plane",
    "wheels-direct-red-plane",
    "rgb-red-native",
    "rgb-red-plane",
    "rgb-blue-plane",
    "rgb-blue-native",
    "direct-red-native",
)


def read(path):
    return json.loads(path.read_text())


def wheel_check(times, poses):
    """Independent inverse-kinematic demand for a reference path, sampling every 2 ms."""
    curve = CubicSpline(times, poses[:, :3], bc_type="clamped")
    t = np.arange(0.02, times[-1] - 0.015, 0.002)
    vel, acc = wheel_vectors(curve, t)
    speed = np.linalg.norm(vel, axis=2)
    steer = (vel[:, :, 0] * acc[:, :, 1] - vel[:, :, 1] * acc[:, :, 0]) / np.maximum(speed**2, 1e-15)
    peak = RPM_PER_RAD_S * (speed / RADII / DRIVE_RATIO + np.abs(steer) / STEER_RATIO)
    return {
        "peak_motor_rpm": float(peak.max()),
        "peak_steer_rpm": float(abs(steer).max() * RPM_PER_RAD_S),
        "peak_base_m_s": float(np.linalg.norm(curve(t, 1)[:, :2], axis=1).max()),
        "peak_yaw_rad_s": float(abs(curve(t, 1)[:, 2]).max()),
    }


def inspect(folder):
    summary = read(folder / "summary.json")
    if "continuation" not in summary:
        if summary["success"] or ("failure" not in summary and not summary.get("audit", {}).get("failures")):
            raise ValueError(f"unfinished opening in {folder}")
        return summary
    data = read(folder / "intercept.json")
    r = summary["continuation"]
    if r != data["result"]:
        raise ValueError("summary and replay are from different runs")
    frames = data["frames"]
    times = np.array([f["t"] for f in frames])
    pose = np.array([f["pose"] for f in frames])
    names = [display_name(s, r["blue"]) for s in NAMES]
    adaptive = r["options"].get("adaptive", False)
    idx = names.index(r["target"]) if r["target"] is not None else IDX
    ball = np.array([f["balls"][idx] for f in frames])
    tip = np.array([f["tip"] for f in frames])
    held = np.array([f["held"] for f in frames], bool)
    start = r["handoff_s"]
    opening = [json.loads(s) for s in (folder / "trace.jsonl").read_text().splitlines()]
    source = opening[-1]
    original = np.array(source["pose"])
    if r["blue"]:
        original[:2] = world(original[:2], True)
        original[2] -= math.pi
    if not (
        r["same_stage"]
        and source["t_s"] == start
        and len(r["camp_at_end"]) == 4
        and np.allclose(pose[0], original, atol=1e-6, rtol=0.0)
        and np.allclose(
            frames[0]["balls"], [world(source["balls"][n], r["blue"]) for n in names], atol=1e-6, rtol=0.0
        )
    ):
        raise ValueError("handoff discontinuity")
    errors = np.linalg.norm(tip[:, :2] - ball[:, :2], axis=1)
    if r["success"]:
        hull = np.asarray(LOW)
        rear = pose[:, 0] + np.min(
            hull[:, 0] * np.cos(pose[:, 2, None]) - hull[:, 1] * np.sin(pose[:, 2, None]), axis=1
        )
        inside = np.where(rear >= 1.962)[0]
        if len(inside) == 0 or not np.all(rear[inside[0] :] >= 1.962):
            raise ValueError("rear did not clear the mouth")
        r["rear_crossing_s"] = float(start + times[inside[0]])
        r["rear_inside_mm"] = float(1000 * (rear[-1] - 1.962))
    if all(f.get("wheels") for f in frames):
        samples = np.array([f["wheels"] for f in frames])
        rates = np.diff(np.unwrap(samples, axis=0), axis=0) * RPM_PER_RAD_S / np.diff(times)[:, None, None]
        demand = abs(rates[:, :, 0]) / STEER_RATIO + abs(rates[:, :, 1]) / DRIVE_RATIO
        r["measured_wheels"] = {
            "peak_wheel_rpm": float(abs(rates[:, :, 1]).max()),
            "peak_steer_rpm": float(abs(rates[:, :, 0]).max()),
            "peak_motor_rpm": float(demand.max()),
        }
    if "wheel_model" not in r:
        r["reference"] = wheel_check(times, pose)
    if r["success"] and not r.get("bypassed"):
        if not summary["success"]:
            raise ValueError("successful continuation on a failed opening")
        if adaptive:
            path = np.asarray([f["balls"][r["target"]] for f in opening])
            if not (
                idx < 3
                and r["identity_valid"]
                and np.linalg.norm(path[:, :2] - path[0, :2], axis=1).max() > 0.25
            ):
                raise ValueError("the selected ball did not move away from its starting mark")
        elif r["target"] != ("Blue07" if r["blue"] else TARGET):
            raise ValueError("target mismatch")
        elif not (r["push_start_s"] < r["rebound_s"] < start and r["opening_displacement_m"] > 1.0):
            raise ValueError("no push and rebound")
        speed = np.linalg.norm(np.array([f["velocity"] for f in frames])[:, :2], axis=1)
        focus = r["search"]["focus"] if adaptive else ACQUIRE
        moving = (times >= focus) & (times <= r["raised_s"])
        dwell = np.array([f["phase"] == "seat" for f in frames])
        centred = np.array([f["phase"] in ("descend", "seat") for f in frames])
        sample = np.where(dwell)[0][0]
        body_displacement = np.linalg.norm(np.diff(pose[moving, :2], axis=0), axis=1).sum()
        if not (
            np.max(np.abs(np.diff(times) - 0.01)) < 1e-8
            and speed[moving].min() > 0.05
            and speed[sample] > 0.05
            and (np.linalg.norm(frames[sample]["velocity_ball"][:2]) > 0.005)
            == (r["moving_ball"] if adaptive else True)
            and body_displacement > 0.30
            and dwell.sum() * 0.01 >= DWELL
            and errors[centred].max() <= POS
            and r["peak_relative_mm_s"] <= SPEED * 1000
        ):
            raise ValueError("moving pickup not demonstrated")
        if not (
            held[-1]
            and np.all(held[np.argmax(held) :])
            and errors[held].max() <= POS
            and ball[-1, 2] - 0.0325 >= CARRY - 0.002
            and pose[-1, 0] > 2.35
            and 2.0 < ball[-1, 1] < 2.962
            and ball[-1, 0] > 1.962
        ):
            raise ValueError("did not carry the ball inside")
        images = [s for s in data["camera"] if s["t"] >= r["raised_s"]]
        if not images or not all(s["raised"] for s in images):
            raise ValueError("missing raised image evidence")
        r["independent"] = {
            "distance_during_pickup_m": float(body_displacement),
            "peak_held_xy_mm": float(errors[held].max() * 1000),
            "end_height_mm": float((ball[-1, 2] - 0.0325) * 1000),
            "contact_match_s": float(times[sample] + start),
            "end_match_s": float(times[-1] + start),
            "raised_images_to_end": len(images),
        }
    if r["rgb"] and any(not (folder / "eye/images" / item["file"]).is_file() for item in data["camera"]):
        raise ValueError("missing camera exposure")
    return summary


def make(work, dest):
    checks = {k: inspect(work / k) for k in RUNS}
    if any(not checks[k]["success"] for k in RUNS if k not in ("box-rgb-red-plane", "rgb-blue-native")):
        raise ValueError("required evidence missing")
    if checks["box-rgb-red-plane"]["success"]:
        raise ValueError("unexpected solid box result")
    tests = read(work / "trials.json")
    if any(v["success"] for v in tests["guards"].values()):
        raise ValueError("guard false positive")
    run = read(work / "wheels-rgb-red-plane/intercept.json")
    frames = run["frames"]
    hand = run["result"]["handoff_s"]
    strip = work / "strips"
    times = read(strip / "times.json")
    pictures = []
    for i, stamp in enumerate(times):
        if stamp < hand:
            continue
        blob = (strip / f"{i}.webp").read_bytes()
        pictures.append([round((stamp - hand) * 1000), base64.b64encode(blob).decode("ascii")])
    if pictures[0][0] != 0 or pictures[-1][0] != round(1000 * frames[-1]["t"]):
        raise ValueError("missing start or finish")
    points = []
    for i, f in enumerate(frames):
        x, y, yaw = f["pose"][:3]
        bx, by, bz = f["balls"][IDX]
        speed = math.hypot(*f["velocity_ball"][:2])
        if f["held"]:
            speed = math.dist([bx, by], frames[i - 1]["balls"][IDX][:2]) / 0.010
        points.append(
            [
                round(v * 1000)
                for v in (
                    x,
                    y,
                    yaw,
                    bx,
                    by,
                    bz - 0.0325,
                    *f["tip"][:2],
                    math.hypot(*f["velocity"][:2]),
                    speed,
                )
            ]
        )
    payload = {
        "pictures": pictures,
        "points": points,
        "hull": np.round(LOW, 4).tolist(),
        "handoff": hand,
        "events": [[round(t * 1000), k] for t, k in run["result"]["events"]],
    }
    html = Path(__file__).with_name("running_review.html").read_text()
    html = html.replace("__MOTION__", json.dumps(payload, allow_nan=False, separators=(",", ":")))
    if len(html.encode()) > 1_000_000:
        raise ValueError("reduce the review image-strip size")
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "index.html").write_text(html)
    (dest / "results.json").write_text(
        json.dumps({"stages": checks, "paired": tests}, allow_nan=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    make(args.work, args.dest)
