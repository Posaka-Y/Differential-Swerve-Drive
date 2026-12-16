"""Replay committed field wheel targets in PhysX without the trajectory follower."""
import argparse
import csv
import hashlib
import json
import math
import os
import sys
import traceback
from contextlib import ExitStack
from pathlib import Path
from statistics import median

import numpy as np

from curve_validation import check_model
from drive import (DEFAULT_ASSET, DRIVE_RATIO, DT, GEAR_EFFICIENCY, RPM_PER_RAD_S,
                   STEER_RATIO, TORQUE_PER_RAW)
from lab_batch import DEFAULT_LIBRARY, build_scene
from lab_translation_odometry import COUNTS_PER_RAD
from odom_roller_contact import JOINTS
from runlog import decode_rx, decode_tx
from steer_tune import SteeringControl


def first_rest_end(rows):
    """Replay the observed turnaround, including a run stopped before the return."""
    steps = [r for r in rows if r.get("event") == "float_step"]
    if [(s["index"], s["kind"]) for s in steps[:3]] != [
            (0, "rest"), (1, "trajectory"), (2, "rest")]:
        raise ValueError("Expected a recorded first trajectory and following rest")
    ends = [r["t"] for r in rows if r.get("event") == "trajectory_step_end"
            and r["index"] == 1 and r.get("done")]
    if len(ends) != 1 or not steps[1]["t"] < ends[0] <= steps[2]["t"]:
        raise ValueError("First trajectory was not completed")
    stop = steps[2]
    limit = steps[3]["t"] if len(steps) > 3 else next(
        (r["t"] for r in rows if r.get("event") == "manual_end"), -1.)
    if stop["seconds"] < 3. or limit < stop["t"] + 3.:
        raise ValueError("Incomplete three-second rest")
    # Keep the last 50 ms clear of the next step or shutdown.
    return stop["t"] + 2.95


def load_run(path, *, through_first_rest=False):
    rows = [json.loads(line) for line in (path / "manual.jsonl").read_text().splitlines()]
    start, = (row["t"] for row in rows if row.get("event") == "float_step" and row["index"] == 1)
    if through_first_rest:
        end = first_rest_end(rows)
    else:
        end, = (row["t"] for row in rows if row.get("event") == "trajectory_step_end")
    commands, states = [], [[], [], []]
    pending = {}
    for row in rows:
        if not start - 1.65 <= row.get("t", -1) <= end + .07:
            continue
        when = row["t"]
        if (ident := row.get("tx_id")) in ("0x231", "0x232", "0x233", "0x21"):
            raw = bytes.fromhex(row["data"])
            key = raw[:20]  # boot, epoch, sequence
            _, frame = decode_tx(int(ident, 16), raw)
            if ident != "0x21":
                pending.setdefault(key, {})[int(ident[-1])] = frame
            else:
                if set(pending.get(key, {})) != {1, 2, 3}:
                    raise ValueError(f"Incomplete COMMIT at {when - start:.3f}s in {path}")
                commands.append((when, frame["seq"], [pending[key][i] for i in (1, 2, 3)]))
                pending.clear()
        if (ident := row.get("id")) in ("0x2b1", "0x2b2", "0x2b3"):
            _, frame = decode_rx(int(ident, 16), bytes.fromhex(row["data"]))
            if frame["validity"] == 31 and not frame["errors"]:
                states[int(ident[-1]) - 1].append((when, frame["steer_deg"], frame["wheel_rpm"], frame["applied_seq"]))
    zero = next(t for t, _, _ in commands if t >= start)
    first = max(i for i, (t, _, _) in enumerate(commands) if t <= zero - 1.5)
    commands = [(t-zero, seq, frames) for t, seq, frames in commands[first:] if t <= end]
    times = np.asarray([t for t, _, _ in commands])
    if np.any(np.diff(times) <= 0) or np.max(np.diff(times)) >= .05 or end-zero-times[-1] >= .05:
        raise ValueError(f"Invalid COMMIT timing in {path}")
    if any((b[1]-a[1]) % (1 << 32) != 1 for a, b in zip(commands, commands[1:])):
        raise ValueError(f"Missing COMMIT sequence in {path}")
    states = [np.asarray(s, dtype=float) - [zero, 0, 0, 0] for s in states]
    if any(np.any(np.diff(s[:, 0]) <= 0) or np.max(np.diff(s[:, 0])) > .06 for s in states):
        raise ValueError(f"Invalid state timing in {path}")
    keys = ("duration_us", "steer_deg", "steer_rate_dps", "steer_accel_dps2", "wheel_rpm", "wheel_accel_rpm_s")
    values = np.asarray([[[f[k] for k in keys] for f in frames] for _, _, frames in commands])
    return times, values, states, end-zero, {seq:t for t, seq, _ in commands}


def sample(times, values, when):
    slot = np.searchsorted(times, when, side="right") - 1
    duration, steer, rate, accel, wheel, wheel_accel = values[slot].T
    elapsed = np.maximum(when - times[slot], 0.0)
    t = np.minimum(duration * 1e-6, elapsed)
    active = elapsed < duration * 1e-6
    return np.stack((steer + rate*t + .5*accel*t*t, (rate + accel*t)*active,
                     accel*active, wheel + wheel_accel*t), axis=1)


def odom_tread_vertices(stage, view):
    """Get the three collision meshes' vertices expressed in their rigid body frames."""
    from pxr import Gf, UsdGeom, UsdPhysics

    cache = UsdGeom.XformCache()
    result = []
    for name in JOINTS:
        joint = UsdPhysics.Joint.Get(stage, f"/World/envs/env_00000/Robot/Physics/{name}")
        body_path, = joint.GetBody1Rel().GetTargets()
        body = stage.GetPrimAtPath(body_path)
        tread = UsdGeom.Mesh.Get(stage, body_path.AppendChild("tread_collision"))
        tread_to_body = (cache.GetLocalToWorldTransform(tread.GetPrim())
                         * cache.GetLocalToWorldTransform(body).GetInverse())
        vertices = np.array([tread_to_body.Transform(Gf.Vec3d(*p)) for p in tread.GetPointsAttr().Get()])
        link = view.shared_metatype.link_names.index(body.GetName())
        result.append((link, vertices, str(body_path).split("/env_00000", 1)[1]))
    return result


def replay(args, runs):
    import omni.physics.tensors
    import torch
    from isaaclab.sim import SimulationCfg, SimulationContext
    from isaaclab_physx.physics.physx_manager_cfg import PhysxCfg
    from pxr import UsdUtils

    sim = SimulationContext(SimulationCfg(device=args.device, dt=DT,
        physics_prim_path="/World/PhysicsScene", physics=PhysxCfg(), create_stage_in_memory=True))
    cases = [dict(environment=i, friction=args.friction, distance_m=5) for i in range(len(runs))]
    roots, _, geometry, zeros, signs, names = build_scene(sim.stage, DEFAULT_ASSET, cases)
    layers = check_model(sim.stage, DEFAULT_ASSET, cases)
    if args.inspect_odom_treads:
        from pxr import PhysxSchema, UsdPhysics

        for index in range(len(cases)):
            for name in JOINTS:
                joint = UsdPhysics.Joint.Get(sim.stage, f"/World/envs/env_{index:05d}/Robot/Physics/{name}")
                path, = joint.GetBody1Rel().GetTargets()
                PhysxSchema.PhysxContactReportAPI.Apply(sim.stage.GetPrimAtPath(path)).CreateThresholdAttr(0.)
    sim.reset()
    sim.step(render=False)
    tensor = omni.physics.tensors.create_simulation_view("torch",
        stage_id=UsdUtils.StageCache.Get().GetId(sim.stage).ToLongInt())
    view = tensor.create_articulation_view(roots[0].replace("/env_00000/", "/env_*/"))
    order = [roots.index(p) for p in view.prim_paths]
    if sorted(order) != list(range(len(runs))):
        raise ValueError("Invalid articulation mapping")
    # Field ID1 is left front, ID2 right front, ID3 rear. CAD front is -Y.
    geom = np.asarray(geometry)
    mapping = [int(np.argmax(geom[:, 0])), int(np.argmin(geom[:, 0])), int(np.argmax(geom[:, 1]))]
    if len(set(mapping)) != 3:
        raise ValueError(f"Ambiguous wheel positions: {geom.tolist()}")
    steer, wheel = (torch.tensor([view.shared_metatype.dof_names.index(names[i][j]) for i in mapping],
                                 device=args.device) for j in (0, 1))
    signs = np.asarray(signs)[mapping]
    zeros = np.asarray(zeros)[mapping]
    # At the parallel-front posture each wire-positive wheel points along or
    # opposite CAD forward. Determine encoder turns separately for each lane.
    front_wire = np.array([-60., 60., 0.])
    front_cad = np.where(np.asarray(args.front_wheel_sign) > 0, -90., 90.)
    count = len(runs)
    ids = torch.arange(count, dtype=torch.int32, device=args.device)
    initial = []
    for i in order:
        times, _, states, _, _ = runs[i]
        indices = [np.searchsorted(s[:, 0], times[0], side="right") - 1 for s in states]
        if any(index < 0 or times[0] - s[index, 0] > .06
               for s, index in zip(states, indices, strict=True)):
            raise ValueError("Missing pre-roll feedback for the initial state")
        initial.append([s[index, 1:3] for s, index in zip(states, indices, strict=True)])
    initial = np.asarray(initial)
    relative_front = (initial[:,:,0] - front_wire + 180) % 360 - 180
    initial_angle = (front_cad + relative_front - zeros + 180) % 360 - 180
    offsets = initial[:,:,0] - initial_angle - zeros
    odom_joints = [view.shared_metatype.dof_names.index(name) for name in JOINTS]
    pos = view.get_dof_positions().clone()
    pos[:, steer] = torch.as_tensor(np.deg2rad(initial_angle)*signs,
                                  dtype=pos.dtype, device=args.device)
    view.set_dof_positions(pos, ids)
    for _ in range(750):
        sim.step(render=False)
    pos = view.get_dof_positions().clone()
    pos[:, steer] = torch.as_tensor(np.deg2rad(initial_angle)*signs,
                                  dtype=pos.dtype, device=args.device)
    velocity = torch.zeros_like(pos)
    velocity[:, wheel] = torch.as_tensor(initial[:,:,1]/RPM_PER_RAD_S, dtype=pos.dtype, device=args.device)
    view.set_dof_positions(pos, ids)
    view.set_dof_velocities(velocity, ids)
    view.set_root_velocities(torch.zeros_like(view.get_root_velocities()), ids)
    efforts = torch.zeros_like(pos)
    feedback = np.zeros((count, 3, 3), dtype=np.float32)
    target = np.zeros((count, 3, 4), dtype=np.float32)
    traces = [[] for _ in runs]
    body = [[] for _ in runs]
    contact = [[] for _ in runs]
    if args.inspect_odom_treads:
        from scipy.spatial.transform import Rotation

        odom_treads = odom_tread_vertices(sim.stage, view)
        lane_paths = [p.split("/Robot", 1)[0] for p in view.prim_paths]
        force_views = [[tensor.create_rigid_contact_view(env + suffix, [env + "/Floor"])
                        for _, _, suffix in odom_treads] for env in lane_paths]
    odom_previous = None
    odom_rotation = np.zeros((count, 3))
    with ExitStack() as stack:
        control = SteeringControl(args.library, geom[mapping], count, stack)
        limits = view.get_dof_max_velocities().clone()
        limits[:, steer], limits[:, wheel] = control.velocity_limits
        # Same equivalent encoder joint speed cap as lab_curve_night.py.
        limits[:, odom_joints] = 7500.0 * math.tau / 60.0
        view.set_dof_max_velocities(limits, ids.to(limits.device))
        for tick in range(max(round((end-times[0])/DT) for times, _, _, end, _ in runs)+1):
            pos = view.get_dof_positions().cpu().numpy()
            velocity = view.get_dof_velocities().cpu().numpy()
            angles = np.rad2deg(pos[:, steer.tolist()])*signs + zeros + offsets
            speeds = velocity[:, wheel.tolist()]*RPM_PER_RAD_S
            feedback[:,:,0] = np.rint(angles*4096/360)*(360/4096)
            msteer = velocity[:, steer.tolist()]*signs*RPM_PER_RAD_S/STEER_RATIO
            mwheel = speeds/DRIVE_RATIO
            m1, m2 = np.rint(19*(msteer+mwheel)), np.rint(19*(msteer-mwheel))
            feedback[:,:,1] = (m1+m2)*STEER_RATIO/38
            feedback[:,:,2] = (m1-m2)*DRIVE_RATIO/38
            odom_angle = pos[:, odom_joints]
            if odom_previous is not None:
                odom_rotation = odom_rotation + (odom_angle - odom_previous + math.pi) % math.tau - math.pi
            odom_previous = odom_angle.copy()
            if tick % 10 == 0:
                root = view.get_root_transforms().cpu().numpy()
                encoders = np.rint(odom_rotation * COUNTS_PER_RAD)
                if args.inspect_odom_treads:
                    links = view.get_link_transforms().cpu().numpy()
                    minimum_z = []
                    for link, vertices, _ in odom_treads:
                        transform = links[:, link]
                        up = Rotation.from_quat(transform[:, 3:]).as_matrix()[:, 2, :]
                        minimum_z.append(transform[:, 2] + np.min(up @ vertices.T, axis=1))
                    tread_z = np.asarray(minimum_z).T
                    load_z = [[float(sensor.get_contact_force_matrix(dt=DT).cpu()[0, 0, 2])
                               for sensor in lane] for lane in force_views]
            for lane, i in enumerate(order):
                times, values, _, end, _ = runs[i]
                when = times[0] + tick*DT
                if when <= end + DT:
                    target[lane] = sample(times, values, when)
                    traces[i].append(np.column_stack((np.full(3, when), target[lane][:, [0, 3]],
                                                       feedback[lane][:, [0, 2]])))
                    if tick % 10 == 0:
                        body[i].append([when, *root[lane], *encoders[lane]])
                        if args.inspect_odom_treads:
                            contact[i].append([when, *tread_z[lane], *load_z[lane]])
                else:
                    target[lane, :, 1:] = 0
            m1, m2 = control.joint_currents(target, feedback).astype(np.int32).transpose(2, 0, 1)
            torque = TORQUE_PER_RAW*GEAR_EFFICIENCY
            efforts[:, steer] = torch.as_tensor((m1+m2)*signs*torque/STEER_RATIO,
                                                dtype=efforts.dtype, device=args.device)
            efforts[:, wheel] = torch.as_tensor((m1-m2)*torque/DRIVE_RATIO,
                                                dtype=efforts.dtype, device=args.device)
            view.set_dof_actuation_forces(efforts, ids)
            sim.step(render=False)
    return traces, body, contact, mapping, layers


def launch_response(command_time, command, actual_time, actual):
    """Time from 10% to 90% of the first-second commanded excursion."""
    initial = command[0]
    peak_index = int(np.argmax(np.abs(command - initial)))
    change = command[peak_index] - initial
    if abs(change) < 1e-6:
        return None

    def crossing(time, value, fraction):
        progress = (value - initial) / change
        hits = np.flatnonzero(progress >= fraction)
        if not len(hits):
            return None
        i = hits[0]
        if i == 0:
            return float(time[0])
        return float(np.interp(fraction, progress[i-1:i+1], time[i-1:i+1]))

    reference = crossing(command_time, command, .1)
    begin = crossing(actual_time, actual, .1)
    end = crossing(actual_time, actual, .9)
    return dict(delay_ms=None if begin is None else 1000 * (begin - reference),
                rise_ms=None if end is None else 1000 * (end - begin),
                overshoot=max(0., float(np.max(np.sign(change) * (actual - command[peak_index])))))


def first_second(sim, states, commits):
    """Evaluate at real feedback timestamps, with no time shift."""
    units = []
    for i, real in enumerate(states):
        take = real[(real[:, 0] >= 0) & (real[:, 0] <= 1)]
        errors = np.stack([np.interp(take[:, 0], sim[:, i, 0], sim[:, i, j]) - take[:, k]
                           for j, k in ((3, 1), (4, 2))], axis=1)
        if len(take) < 2 or not np.isfinite(errors).all():
            raise ValueError("Missing first-second comparison")
        ages = [1000*(t-commits[seq]) for t, _, _, seq in take if seq in commits]
        command = sim[(sim[:, i, 0] >= 0) & (sim[:, i, 0] <= 1), i]
        response = {}
        for label, target_column, sim_column, field_column in (
                ("steer_deg", 1, 3, 1), ("wheel_rpm", 2, 4, 2)):
            response[label] = dict(
                field=launch_response(command[:, 0], command[:, target_column], take[:, 0], take[:, field_column]),
                simulation=launch_response(command[:, 0], command[:, target_column], command[:, 0], command[:, sim_column]))
        units.append(dict(id=i+1, samples=len(take), rms_deg_rpm=np.sqrt(np.mean(errors**2, axis=0)).tolist(),
                          peak_deg_rpm=np.max(np.abs(errors), axis=0).tolist(),
                          tx_to_observed_applied_ms=median(ages) if ages else None, launch=response))
    return units


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--library", type=Path, default=DEFAULT_LIBRARY)
    parser.add_argument("--friction", type=float, default=.45)
    parser.add_argument("--front-wheel-sign", type=int, choices=(-1, 1), nargs=3,
                        default=(-1, 1, 1), metavar=("ID1", "ID2", "ID3"),
                        help="Signs of wire RPM when moving forward in the parallel posture")
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--inspect-odom-treads", action="store_true",
                        help="Log passive-wheel tread heights and floor normal forces")
    parser.add_argument("--kit-args", default="", help="Optional Kit startup settings")
    parser.add_argument("--experience", default="", help="Optional Isaac Lab experience file")
    parser.add_argument("--through-first-rest", action="store_true",
                        help="Stop after the first trajectory and 2.95 s of its recorded rest")
    args = parser.parse_args()
    runs = [load_run(path, through_first_rest=args.through_first_rest) for path in args.runs]
    args.output.mkdir(parents=True, exist_ok=False)
    from isaaclab.app import AppLauncher

    app = AppLauncher(headless=True, device=args.device, kit_args=args.kit_args,
                      experience=args.experience).app
    try:
        traces, body, contact, mapping, layers = replay(args, runs)
        summary = dict(friction=args.friction, through_first_rest=args.through_first_rest,
                       field_to_usd_module=[i+1 for i in mapping],
                       front_wheel_sign=list(args.front_wheel_sign),
                       odom_joint_limit_rpm=7500,
                       usd_sha256=layers, library_sha256=hashlib.sha256(args.library.read_bytes()).hexdigest(), runs=[])
        for i, (path, trace, (_, _, states, _, commits)) in enumerate(zip(args.runs, traces, runs, strict=True)):
            trace = np.asarray(trace)
            with (args.output / f"sim-{i+1}.csv").open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(("unit", "elapsed_s", "steer_cmd_deg", "wheel_cmd_rpm", "steer_deg", "wheel_rpm"))
                for row in trace:
                    writer.writerows((unit, *v) for unit, v in enumerate(row, 1))
            np.savetxt(args.output / f"body-{i+1}.csv", np.asarray(body[i]), delimiter=",",
                       header="elapsed_s,x_m,y_m,z_m,qx,qy,qz,qw,j4_count,j5_count,j6_count", comments="")
            if args.inspect_odom_treads:
                np.savetxt(args.output / f"treads-{i+1}.csv", np.asarray(contact[i]), delimiter=",",
                           header="elapsed_s,j4_min_z_m,j5_min_z_m,j6_min_z_m,j4_floor_n,j5_floor_n,j6_floor_n",
                           comments="")
            summary["runs"].append(dict(run=str(path), units=first_second(trace, states, commits)))
        (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    except Exception:
        # Kit can exit during close before the Python exception unwinds.
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
    app.close()


if __name__ == "__main__":
    main()
