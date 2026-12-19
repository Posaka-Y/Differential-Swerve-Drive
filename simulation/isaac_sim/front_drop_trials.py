"""First supply into a stationary, released Front3. No hardware connections."""

import argparse
import json
import multiprocessing as mp
from pathlib import Path

import numpy as np
from camp_deposit_bench import RADIUS, DropPhysics, Field
from pxr import UsdGeom, UsdPhysics

OUT = Path(__file__).resolve().parents[2] / "tmp/front-drop"
BALL = "Red12"
Z = 0.387891


def prepare():
    global p, home, ball_id
    field = Field()
    # DropPhysics uses the same N-7876 asset via RedCamp. Verify equivalence.
    a, b = (
        field.stage.GetPrimAtPath("/Field/Baskets/" + name)
        for name in ["RedCamp", "Front3"]
    )
    assert (
        UsdPhysics.MassAPI(a).GetMassAttr().Get()
        == UsdPhysics.MassAPI(b).GetMassAttr().Get()
    )

    def geometry(body):
        return [
            (
                c.GetName(),
                str(UsdGeom.Mesh(c).GetPointsAttr().Get())
                if c.IsA(UsdGeom.Mesh)
                else str(UsdGeom.Cylinder(c).GetRadiusAttr().Get()),
            )
            for c in body.GetChild("Colliders").GetChildren()
        ]

    assert geometry(a) == geometry(b) and len(geometry(a)) == 33
    field.camps["RedCamp"] = field.camps["Front3"]
    p = DropPhysics(field, "Red", [BALL])
    m, d = p.model, p.data
    ball_id = m.body(BALL).id
    d.joint(BALL).qpos[:3] = [1, 1, RADIUS]
    p.mj.mj_step(m, d, nstep=500)
    home = d.qpos.copy()


def run(case):
    short, err, angle, speed, va = case
    m, d = p.model, p.data
    p.mj.mj_resetData(m, d)
    d.qpos[:] = home

    def unit(theta):
        return np.array([np.cos(theta), np.sin(theta)])

    xy = unit(angle) * err - [short, 0]
    d.joint(BALL).qpos[:3] = home[:3] + np.r_[xy, Z]
    d.joint(BALL).qvel[:2] = speed * unit(va)
    p.mj.mj_forward(m, d)
    rim = False
    for _ in range(60):
        p.mj.mj_step(m, d)
        if d.ncon and np.any(m.geom_bodyid[d.contact.geom] == ball_id):
            rim = True
    p.mj.mj_step(m, d, nstep=815)
    stable = True
    for _ in range(25):
        p.mj.mj_step(m, d, nstep=5)
        p.mj.mj_forward(m, d)
        stable &= p.contained(BALL) and np.linalg.norm(d.joint(BALL).qvel[:3]) < 0.025
    inside = bool(p.contained(BALL))
    p.mj.mj_step(m, d, nstep=1375)
    settled = True
    for _ in range(25):
        p.mj.mj_step(m, d, nstep=5)
        p.mj.mj_forward(m, d)
        settled &= p.contained(BALL) and np.linalg.norm(d.joint(BALL).qvel[:3]) < 0.025
    return {
        "settled5": bool(settled),
        "inside5": bool(p.contained(BALL)),
        "short_mm": round(short * 1000),
        "error_mm": round(err * 1000),
        "direction": angle,
        "speed": speed,
        "velocity_direction": va,
        "rho_mm": round(np.linalg.norm(xy) * 1000, 2),
        "rim": bool(rim),
        "stored": bool(stable),
        "inside": inside,
        "end": p.local_ball(BALL).tolist(),
    }


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True, parents=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--slow", action="store_true")
    slow = parser.parse_args().slow
    prepare()
    print("rest", home[:7], run((0.055, 0.0, 0.0, 0.0, 0.0)), flush=True)
    cases = [
        (s, r, a, v, b)
        for s in [0.055, 0.035, 0.015]
        for r in [0, 0.02, 0.04, 0.05, 0.06, 0.08, 0.10, 0.12, 0.16]
        for a in np.arange(32 if r else 1) * np.pi / 16
        for v, b in [(0.0, 0.0)] + [(0.15, w) for w in np.arange(4) * np.pi / 2]
    ]
    name = "settling.jsonl"
    if slow:
        name = "slow.jsonl"
        cases = [
            (0.035, r, a, v, b)
            for r in [0.02, 0.04]
            for a in np.arange(32) * np.pi / 16
            for v in [0.01, 0.025, 0.05, 0.1]
            for b in np.arange(4) * np.pi / 2
        ]
    with mp.get_context("fork").Pool(10) as pool, (OUT / name).open("w") as file:
        for item in pool.imap_unordered(run, cases, chunksize=8):
            print(json.dumps(item), file=file, flush=True)
