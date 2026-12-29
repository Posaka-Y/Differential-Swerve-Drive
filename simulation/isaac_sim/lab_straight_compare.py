"""Compare one recorded four-way straight trial with Isaac Lab USD clones in one PhysX scene."""
import argparse
from contextlib import ExitStack, closing
import gzip
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import time

import drive
from heading_hold_trials import configure
from keyboard_drive import FLOOR_SIZE_M, KEYBOARD_BENCH_SETTINGS, LIDAR_FORWARD_DEG, ParallelSteering
from straight_f405_drive_trials import F405Yaw, IMU, load_f405, tune_drive


class HostControlView:
    """Move PhysX CUDA observations/commands across the existing host firmware ABI."""
    def __init__(self, view, device):
        self.view = view
        self.device = device
        self.shared_metatype = view.shared_metatype
        self.batch = None
        self.row = 0

    def __getattr__(self, name):
        if self.batch is not None:
            if name in self.batch.fields:
                return lambda: self.batch.fields[name][self.row:self.row + 1]
            if name == "set_dof_actuation_forces":
                return lambda values, indices: self.batch.efforts.__setitem__(self.row, values[0])
        method = getattr(self.view, name)
        if name.startswith("get_"):
            return lambda: method().cpu().numpy()
        if name.startswith("set_"):
            import torch
            device = "cpu" if name == "set_dof_max_velocities" else self.device
            return lambda values, indices: method(torch.as_tensor(values, device=device),
                                                  torch.as_tensor(indices, device=device))
        return method


class BatchTransfers:
    """One host read per state tensor and one GPU effort write per shared step."""
    def __init__(self, view, device):
        import torch
        self.view = view
        self.device = device
        self.ids = torch.arange(view.count, dtype=torch.int32, device=device)
        self.fields = dict.fromkeys(("get_root_transforms", "get_root_velocities",
                                     "get_dof_positions", "get_dof_velocities"))
        self.refresh()
        import numpy as np
        self.efforts = np.zeros_like(self.fields["get_dof_positions"])

    def refresh(self):
        for name in self.fields:
            self.fields[name] = getattr(self.view, name)().cpu().numpy()

    def apply(self):
        import torch
        self.view.set_dof_actuation_forces(torch.as_tensor(self.efforts, device=self.device), self.ids)


def run_batch(args, profiles, case, stream=None, *, cases=None, lane_offsets=None, bulk=False, before_drive=None, lateral_cases=None, lateral_api=None, roller_mu=None, steering_blend=None):
    import omni.physics.tensors
    import torch
    from isaaclab import cloner
    from pxr import Gf, PhysxSchema, Usd, UsdGeom, UsdPhysics, UsdShade, UsdUtils

    cases = [case] * len(profiles) if cases is None else cases
    friction = case[2]
    if len(cases) != len(profiles) or any(c[2] != friction for c in cases):
        raise ValueError("The shared floor requires one friction value for all cases")
    from isaaclab.sim import SimulationCfg, SimulationContext
    from isaaclab_physx.physics.physx_manager_cfg import PhysxCfg
    dt = .001 if lateral_cases is not None else KEYBOARD_BENCH_SETTINGS["physics_dt"]
    sim = SimulationContext(SimulationCfg(device=args.device, dt=dt,
                            physics_prim_path="/World/PhysicsScene", physics=PhysxCfg(),
                            create_stage_in_memory=True))
    stage = sim.stage
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.)
    scene = UsdPhysics.Scene.Define(stage, "/World/PhysicsScene")
    scene.CreateGravityDirectionAttr(Gf.Vec3f(0, 0, -1))
    scene.CreateGravityMagnitudeAttr(9.81)
    PhysxSchema.PhysxSceneAPI.Apply(scene.GetPrim()).CreateTimeStepsPerSecondAttr(round(1/dt))
    floor = UsdGeom.Cube.Define(stage, "/World/Floor")
    floor.CreateSizeAttr(1.)
    floor.AddTranslateOp().Set(Gf.Vec3d(0, 0, -.05))
    floor_size = 80. if lateral_cases is not None else FLOOR_SIZE_M
    floor.AddScaleOp().Set(Gf.Vec3d(floor_size, floor_size, .1))
    UsdPhysics.CollisionAPI.Apply(floor.GetPrim())
    template = "/World/envs/env_{}"
    source = template.format(0)
    UsdGeom.Xform.Define(stage, source)
    robot = UsdGeom.Xform.Define(stage, source + "/Robot").GetPrim()
    asset = drive.DEFAULT_ASSET
    if lateral_cases is not None:
        from f405_ground_motion import FIELD_ROBOT, trial_steps
        from odom_roller_contact import BatchRollerContact, JOINTS, prepare_contacts
        asset = FIELD_ROBOT
    robot.GetReferences().AddReference(str(asset))
    root, geometry, zeros, signs, names, z, treads = drive.prepare_robot(
        stage, robot, round_treads=True, solver_iterations=KEYBOARD_BENCH_SETTINGS["solver_iterations"])
    robot = UsdGeom.Xform(robot)
    if lateral_cases is not None:
        specs = prepare_contacts(stage, robot)
    robot.AddTranslateOp().Set(Gf.Vec3d(0, 0, z))
    material = UsdShade.Material.Define(stage, "/World/ContactMaterial")
    phys = UsdPhysics.MaterialAPI.Apply(material.GetPrim())
    phys.CreateStaticFrictionAttr(friction)
    phys.CreateDynamicFrictionAttr(friction)
    PhysxSchema.PhysxMaterialAPI.Apply(material.GetPrim()).CreateFrictionCombineModeAttr("average")
    for collider in (floor.GetPrim(), *treads):
        UsdShade.MaterialBindingAPI.Apply(collider).Bind(material, materialPurpose="physics")
    positions, orientations = cloner.grid_transforms(len(profiles), 5., device="cpu")
    # Keep env_0 at the same world origin as the recorded baseline.
    positions = positions - positions[0].clone()
    if lane_offsets is not None:
        positions = torch.tensor(lane_offsets, dtype=positions.dtype)
    cloner.usd_replicate(stage, [source], [template], torch.arange(len(profiles)),
                         positions=positions, quaternions=orientations)
    suffix = str(root.GetPath())[len(source):]
    api = load_f405(drive.DEFAULT_LIBRARY.with_name("libdsd_sim_f405.so"))
    def advance():
        sim.step(render=False)
    with ExitStack() as stack:
        stack.callback(SimulationContext.clear_instance)
        sim.reset()
        advance()
        ident = UsdUtils.StageCache.Get().GetId(stage)
        gpu = args.device.startswith("cuda")
        tensor = omni.physics.tensors.create_simulation_view("torch" if gpu else "numpy", stage_id=ident.ToLongInt())
        transfers = None
        if bulk:
            view = tensor.create_articulation_view(template.replace("{}", "*") + suffix)
            paths = list(view.prim_paths)
            if set(paths) != {template.format(i) + suffix for i in range(len(profiles))}:
                raise ValueError("Unexpected cloned articulation paths")
            transfers = BatchTransfers(view, args.device)
        plants = []
        rollers = []
        if lateral_cases is not None:
            rollers.append(BatchRollerContact(tensor, view, specs, [p[:-len(suffix)] for p in paths],
                                              source, floor, friction if roller_mu is None else roller_mu, args.device))
        for i in range(len(profiles)):
            art = tensor.create_articulation_view(template.format(i) + suffix)
            assert art.count == 1
            if gpu:
                art = HostControlView(art, args.device)
            fw = drive.FirmwareControl(drive.DEFAULT_LIBRARY, geometry)
            stack.callback(fw.close)
            plant = drive.SwervePlant(art, fw, zeros, signs, names)
            if lateral_cases is not None:
                limits = art.get_dof_max_velocities().copy()
                limits[0, [art.shared_metatype.dof_names.index(n) for n in JOINTS]] = 7500*math.tau/60
                art.set_dof_max_velocities(limits, plant.indices)
            q = art.get_dof_positions().copy()
            for (steer,_), zero, sign in zip(plant.dofs, zeros, signs):
                q[0,steer] = sign*math.radians(LIDAR_FORWARD_DEG + (0. if lateral_cases is not None else cases[i][3]) - zero)
            art.set_dof_positions(q, plant.indices)
            plants.append(plant)
        for _ in range(round(drive.SETTLE_SECONDS/dt)):
            for roller in rollers:
                roller.apply(dt)
            advance()
        if transfers:
            transfers.refresh()
            for i, plant in enumerate(plants):
                plant.articulation.batch = transfers
                plant.articulation.row = paths.index(template.format(i) + suffix)
        def step_all():
            if transfers:
                transfers.apply()
            for roller in rollers:
                roller.apply(dt)
            advance()
            if transfers:
                transfers.refresh()
        if lateral_cases is not None:
            runners = []
            for plant, (speed, angle, gain) in zip(plants, lateral_cases, strict=True):
                bench = drive.SimulationBench(None, plant, plant.articulation, geometry, None, None, dt)
                bench.advance = lambda: None
                runner = trial_steps(lateral_api, (speed,0.,0.), dt, False, False, speed_trial=True,
                                     drive_seconds=3., lateral_gain=gain, course_angle_deg=angle, shared_bench=bench)
                stack.callback(runner.close)
                runners.append(runner)
            while True:
                results = []
                for runner in runners:
                    try:
                        next(runner)
                    except StopIteration as done:
                        results.append(done.value)
                if results:
                    if len(results) != len(runners):
                        raise RuntimeError("Inconsistent shared physics step count")
                    return results
                step_all()
        drivers, observers, traces = [], [], [[] for _ in profiles]
        for plant, profile, (rpm, _, _, _, seed) in zip(plants, profiles, cases):
            bench = drive.SimulationBench(None, plant, plant.articulation, geometry, None, None, dt)
            bench.advance = lambda: None  # All controls write before the single shared physics step.
            driver = stack.enter_context(closing(ParallelSteering(bench, rpm)))
            configure(driver, "current")
            sensor, tuning = profile.split("_")
            if tuning == "optuna":
                from straight_optuna import steer_blend

                steer_blend(plant.firmware, steering_blend)
            else:
                tune_drive(plant.firmware, None, tuning == "steer")
            obs = F405Yaw(api, driver, IMU[sensor], seed, stack)
            driver.heading_hold.observe = obs.observe
            drivers.append(driver)
            observers.append(obs)
        for _ in range(round(1.2/dt)):
            for obs, driver in zip(observers, drivers):
                obs.sample()
                driver.step((0.,0.,0.))
            step_all()
        origins = []
        for plant, obs in zip(plants, observers):
            if before_drive:
                before_drive(plant)
            art = plant.articulation
            x,y = art.get_root_transforms()[0,:2].tolist()
            yaw,_ = drive.chassis_heading(art,0.)
            angle = math.radians(yaw+LIDAR_FORWARD_DEG)
            origins.append((x,y,yaw,math.cos(angle),math.sin(angle)))
            obs.sample()
        poses = []
        for i in range(round(3.6/dt)):
            for driver, (rpm, direction, *_) in zip(drivers, cases):
                driver.step((direction*rpm/driver.rpm_per_mps if i*dt<3 else 0.,0.,0.))
            step_all()
            for j,(driver,obs,plant,origin) in enumerate(zip(drivers,observers,plants,origins)):
                obs.sample()
                x0,y0,yaw0,c,s = origin
                x,y = plant.articulation.get_root_transforms()[0,:2].tolist()
                yaw,_ = drive.chassis_heading(plant.articulation,yaw0)
                traces[j].append(dict(forward_m=cases[j][1]*(c*(x-x0)+s*(y-y0)),left_m=-s*(x-x0)+c*(y-y0),
                                      yaw_deg=yaw-yaw0,measured_rpm=list(map(float,plant.read_joints()[2::3])),
                                      targets_rpm=list(driver.targets)[3::4]))
                if before_drive:
                    traces[j][-1]["steer_deg"] = list(map(float, plant.read_joints()[::3]))
            if (args.poses or stream) and i % 4 == 0:
                import numpy as np
                frame = np.stack([p.articulation.get_link_transforms()[0] for p in plants])
                if args.poses:
                    poses.append(frame)
                if stream:
                    stream.write(frame.astype("<f4", copy=False).tobytes())
                    stream.flush()
        if args.poses:
            import numpy as np
            np.savez_compressed(args.poses, poses=np.asarray(poses), profiles=profiles,
                                names=plants[0].articulation.shared_metatype.link_names)
    return traces


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("database",type=Path)
    p.add_argument("--group",type=int,default=2)
    p.add_argument("--envs",type=int,choices=(1,2,4),required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--live-pipe",type=Path,help="Stream four-environment link poses to a local viewer")
    p.add_argument("--repeat",type=int,default=1)
    p.add_argument("--poses",type=Path)
    from isaaclab.app import AppLauncher
    AppLauncher.add_app_launcher_args(p)
    args=p.parse_args()
    if (args.live_pipe or args.poses) and args.envs!=4:
        p.error("Pose export requires four environments")
    if args.repeat < 1:
        p.error("repeat must be positive")
    db=sqlite3.connect(args.database.resolve().as_uri()+"?mode=ro",uri=True)
    rows=db.execute("select profile,rpm,direction,friction,initial_steer_offset_deg,seed,trace_json_gzip from runs where group_id=? order by profile",(args.group,)).fetchall()
    db.close()
    assert len(rows)==4 and len({r[1:6] for r in rows})==1
    manifest=json.loads((args.database.parent/"manifest.json").read_text())
    for file in (drive.DEFAULT_ASSET,drive.DEFAULT_LIBRARY,drive.DEFAULT_LIBRARY.with_name("libdsd_sim_f405.so")):
        assert hashlib.sha256(file.read_bytes()).hexdigest()==manifest["hashes"][file.name]
    case=rows[0][1:6]
    ref={r[0]:json.loads(gzip.decompress(r[-1])) for r in rows}
    profiles=list(ref)
    app=AppLauncher(args).app
    try:
        import numpy as np
        results={}
        start=time.monotonic()
        with ExitStack() as outputs:
            stream = outputs.enter_context(args.live_pipe.open("wb")) if args.live_pipe else None
            for _ in range(args.repeat):
                for k in range(0,4,args.envs):
                    batch=profiles[k:k+args.envs]
                    for profile,trace in zip(batch,run_batch(args,batch,case,stream)):
                        old=ref[profile]
                        diffs={}
                        for key in trace[0]:
                            a=np.array([r[key] for r in trace])
                            b=np.array([r[key] for r in old])
                            diffs[key]=float(np.max(np.abs(a-b)))
                        results[profile]=dict(max_abs_diff=diffs,trace=trace)
        data=dict(case=case,envs=args.envs,device=args.device,repetitions=args.repeat,wall_seconds=time.monotonic()-start,results=results)
        args.output.write_text(json.dumps(data,allow_nan=False))
        print({p:r['max_abs_diff'] for p,r in results.items()},flush=True)
    except BaseException:
        import traceback
        traceback.print_exc()
        app.close(exit_code=1)
        raise
    app.close()


if __name__=="__main__":
    main()
