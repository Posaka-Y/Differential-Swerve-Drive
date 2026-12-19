"""CPU-only upper_sysid stage-3 experiment. Paths and interpretation in research note 8."""
from dataclasses import replace
from itertools import product
from pathlib import Path
import argparse
import json
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "simulation/isaac_sim"))
import upper_sysid as sim


class Bench(sim.CServoCore):
    def step(self, p, state, mode, goal, pos, vel, limits):
        # Drop a measurement, never a limit bit or a control tick.
        if len(self.flags) in self.missing:
            pos, vel = self.last
        self.last = pos, vel
        cmd = super().step(p, state, mode, goal, pos, vel, limits)
        self.flags.append(state.flags)
        return cmd


def cases(group):
    if group == "nominal":
        for move in (50, -50, 100, -100):
            yield move, 1, 1, 1, 0, False, 1
    elif group in ("stress", "unseen"):
        distance = 85 if group == "stress" else 72
        yield from product((distance, -distance), (.5, 1.5), (.5, 1.5), (.5, 1.5),
                           (0, 8), (False, True), (.7, 1))
    else:
        for move in (3, -3, 10, -10):
            yield move, 1, 1, 1, 0, False, 1


def run(core, model, src, case, variant):
    move, mass, gravity, friction, lag, drop, cap = case
    p = src.params.copy()
    p["out_max"] *= cap
    if variant in ("F", "G"):
        p["accel_mm_s2"] = 500
    if variant in ("F", "H"):
        p["ka"] = 1.10
    if variant in ("coulomb", "ff_const"):
        p[variant] = 0
    plant = model["plant"].copy()
    plant["effective_mass_kg"] *= mass
    plant["gravity_n"] *= gravity
    for key in plant:
        if "friction" in key or "viscous" in key or "coulomb" in key:
            plant[key] *= friction
    act = model["actuator"].copy()
    act["delay_s"] = act.get("delay_s", 0) + lag / 1000
    # Stationary middle of stroke. Equal initial command for all controllers.
    z = src.axis == "z"
    effort = plant["gravity_n"] * sim.Z_TRAVEL_M_PER_RAD / sim.Z_EFFICIENCY
    t = np.arange(3001) * .001
    trace = replace(src, t=t, origin_mm=0, params=p, posture_r_mm=180,
                    pos_mm=[170], ref_pos_mm=[170], vel_mm_s=[0],
                    cmd_out=[1000 * effort], meas_effort_si=[effort], integral=[0],
                    mode=np.full(len(t), 4), target=np.full(len(t), 170 + move))
    core.flags = []
    period = 4 if z else 1
    core.missing = set(range(120 // period, 128 // period)) if drop else set()
    out = sim.simulate_stage3_closed_loop(core, trace, plant, act)
    err = (out["pos_mm"] - trace.target) * np.sign(move)
    assert np.isfinite(err).all() and np.max(abs(out["cmd_out"])) <= p["out_max"] + .01
    last_bad = np.flatnonzero(abs(err) > 1)
    settle = min(3000, last_bad[-1] + 1) if len(last_bad) else 0
    limited = np.repeat(np.array(core.flags) & 3 != 0, period)
    first = np.flatnonzero(limited)
    recovery = 0
    if len(first):
        clear = np.flatnonzero(np.convolve(limited.astype(int), np.ones(50), "valid") == 0)
        clear = clear[clear > first[0]]
        recovery = (clear[0] if len(clear) else len(limited)) - first[0]
    return [settle, max(0, err.max()), abs(err[-1]), recovery, np.ptp(err[-300:]),
            np.max(abs(out["integral"]))]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("logs", type=Path)
    ap.add_argument("model", type=Path)
    ap.add_argument("group", choices=("nominal", "stress", "small", "unseen"))
    args = ap.parse_args()
    model = json.loads(args.model.read_text())
    core = Bench(ROOT / "firmware/build/axis-research")
    assert core.sha == model["core_sha256_12"]
    for axis, folder in zip("zr", ("z_basic_5", "r_basic")):
        steps = [s for s in sim.load_sysid_dataset(args.logs / folder) if s.kind == "position_step"]
        src = steps[-1]
        variants = ["A", "F", "G", "H"] if axis == "r" else ["A"]
        if args.group == "nominal":
            variants.extend(["coulomb", "ff_const"])
        for variant in variants:
            if variant == "ff_const" and axis == "r":
                continue
            scores = np.array([run(core, model[axis + "_axis"], src, case, variant)
                               for case in cases(args.group)])
            print(axis, variant, len(scores), "timeouts", sum(scores[:, 0] == 3000))
            np.set_printoptions(suppress=True)
            for fn in (np.median, np.std, np.max):
                print(fn.__name__, fn(scores, axis=0).round(4))


if __name__ == "__main__":
    main()
