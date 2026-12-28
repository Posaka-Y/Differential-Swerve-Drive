"""Run the six-ball opening push and the four deposits on one PhysX stage."""
import argparse
import json
import math
from pathlib import Path

import numpy as np

from drive import start_app
from four_ball_physx import BASE_Z, DT, FieldPhysics, replay
from keyboard_drive import COMPETITION_FIELD

PUSH_DT = DT
PUSH_SPEED = .45
PUSH_POINTS = np.array([[.388, 3.462], [.53, 3.462], [.53, 4.39], [.53, 3.45], [.53, 2.42]])
PUSH_PHASES = ("align", "push_north", "cross", "push_south")
RED = tuple(f"Red{i:02d}" for i in range(1, 16))
PUSHED = {"Red01", "Red02", "Red03", "Red05", "Red06", "Red07"}
TARGETS = ("Red04", "Red09", "Red10", "Red11")
UNTOUCHED_LIMIT = .005
PLAN = Path(__file__).with_name("opening_four_ball_plan.json")


def validate_route(plan):
    if tuple(action["ball"] for action in plan["route"]) != TARGETS:
        raise ValueError("Route must use the agreed four-ball order")
    if not np.allclose(plan["start"], [*PUSH_POINTS[-1], 90.], rtol=0, atol=1e-6):
        raise ValueError("The plan must start at the end of the push")
    previous = plan["start"]
    for action in plan["route"]:
        approach, carry = (leg["path"] for leg in action["legs"])
        pickup = action["pickup"]["pose"]
        deposit = action["deposit"]["pose"]
        for a, b in ((previous, approach[0]), (approach[-1], pickup),
                     (pickup, carry[0]), (carry[-1], deposit)):
            if (not np.allclose(a[:2], b[:2], rtol=0, atol=1e-6)
                    or abs(math.remainder(b[2] - a[2], 360.)) > 1e-6):
                raise ValueError(f"Discontinuous base pose in route for {action['ball']}")
        previous = deposit


class Clearance:
    """Check planned moving CAD envelopes against the live field."""
    def __init__(self, library, balls, basket):
        from camp_deposit_bench import CARRY, Field, HEIGHT, MARGIN, Motion, RADIUS, RIM, RobotBounds
        self.field = Field()
        self.bounds = RobotBounds()
        self.motion = Motion(library, self.field, self.bounds, None)
        self.stowed = CARRY.copy()
        self.stowed[1] = self.motion.body.limits[1, 1] - 1e-6
        self.frames = self.motion.body.world(self.stowed)
        self.height, self.margin, self.radius, self.rim = HEIGHT, MARGIN, RADIUS, RIM
        self.balls, self.basket = balls, basket
        self.wall_lo, self.wall_hi = np.asarray(self.field.walls).transpose(1, 0, 2)
        self.checked = {"drive_segments": 0, "arm_segments": 0}

    def obstacles(self, removed, lookahead=0.):
        positions = dict(self.field.supplies)
        for name, view in self.balls.items():
            if name not in removed:
                positions[name] = (view.get_transforms()[0, :3]
                                   + lookahead * view.get_velocities()[0, :3])
        balls = np.array([xyz for name, xyz in positions.items() if name not in removed])
        camps = np.array([self.basket.get_transforms()[0, :3], self.field.camps["BlueCamp"]])
        return balls, camps

    def check(self, centers, extents, padding, balls, camps, payload):
        lo, hi = centers - extents - padding, centers + extents + padding
        if np.any(lo[:, :2] < 0) or np.any(hi[:, :2] > [7., 6.924]):
            return False
        if np.any(np.all((lo[:, None] <= self.wall_hi) & (hi[:, None] >= self.wall_lo), axis=2)):
            return False
        d = np.maximum(np.maximum(lo[:, None, :2] - camps[:, :2], camps[:, :2] - hi[:, None, :2]), 0)
        if np.any((np.sum(d*d, axis=2) <= self.rim**2)
                  & (hi[:, 2, None] >= camps[:, 2]) & (lo[:, 2, None] <= camps[:, 2] + self.height)):
            return False
        d = np.maximum(np.maximum(lo[:, None] - balls, balls - hi[:, None]), 0)
        if np.any(np.sum(d*d, axis=2) <= self.radius**2):
            return False
        if payload is None:
            return True
        lo, hi = payload - padding - self.radius, payload + padding + self.radius
        if np.any(np.all((lo <= self.wall_hi) & (hi >= self.wall_lo), axis=1)):
            return False
        if np.any((lo[2] <= camps[:, 2] + self.height) &
                  (np.linalg.norm(payload[:2] - camps[:, :2], axis=1) <= self.rim + self.radius + padding[0])):
            return False
        return bool(np.all(np.linalg.norm(payload - balls, axis=1) > 2*self.radius + np.linalg.norm(padding)))

    def drive(self, a, b, stored, held, duration):
        from camp_deposit_bench import Dock, yaw_matrix
        delta = b - a
        delta[2] = math.remainder(delta[2], 360.)
        travel = np.linalg.norm(delta[:2]) + .8 * abs(math.radians(delta[2]))
        count = max(1, math.ceil(travel / .004))
        pad = self.margin + travel / (2*count)
        removed = set(stored) | ({held} if held else set())
        for i in range(count):
            f = (i + .5) / count
            pose = a + f*delta
            xyz, rot = np.r_[pose[:2], BASE_Z], yaw_matrix(math.radians(pose[2]))
            centers, extents = self.bounds.boxes(self.frames, rot, xyz)
            fixed = self.bounds.boxes(None, rot, xyz, fixed=True)
            self.motion.dock = Dock(xyz, rot)
            payload = self.motion.ball_world(self.stowed) if held else None
            if not self.check(np.vstack((centers, fixed[0])), np.vstack((extents, fixed[1])),
                              np.array([pad, pad, self.margin]), *self.obstacles(removed, f*duration), payload):
                raise RuntimeError(f"CAD drive clearance failed near {pose.tolist()} with payload {held}")
        self.checked["drive_segments"] += 1

    def arm(self, physics, dock, route):
        from plan_arm_tip import Pose
        self.motion.dock = dock
        removed = set(physics.stored) | {physics.active}
        obstacles = self.obstacles(removed)
        for a, b in zip(route, route[1:]):
            if not self.motion.planner.lib.arm_segment_clear(Pose(*a), Pose(*b)):
                raise RuntimeError(f"Arm self-clearance failed during {physics.active} {physics.phase}")
            d = np.abs(b - a)
            horizontal = self.motion.body.rotation_radius*d[0] + d[2:].sum()
            vertical = d[1] + 1e-5*horizontal
            count = max(1, math.ceil((horizontal + vertical) / .012))
            pad = self.margin + np.array([horizontal, horizontal, vertical]) / (2*count)
            for i in range(count):
                q = a + (b-a)*((i+.5)/count)
                boxes = self.bounds.boxes(self.motion.body.world(q), dock.rotation, dock.xyz)
                payload = self.motion.ball_world(q) if physics.held else None
                if not self.check(*boxes, pad, *obstacles, payload):
                    raise RuntimeError(f"Arm field clearance failed during {physics.active} {physics.phase}")
            self.checked["arm_segments"] += 1


class Trace:
    def __init__(self, balls, basket):
        self.balls, self.basket = balls, basket
        self.frames = []
        self.initial = None
        self.max_shift = dict.fromkeys(RED, 0.)
        self.max_rise = dict.fromkeys(RED, 0.)

    def positions(self):
        return {name: view.get_transforms()[0, :3].copy() for name, view in self.balls.items()}

    def record(self, time, phase, pose, active=None, held=None, stored=(), tip=None):
        points = self.positions()
        if self.initial is None:
            self.initial = points
        for name, pos in points.items():
            diff = (pos - self.initial[name]) * 1000
            self.max_shift[name] = max(self.max_shift[name], float(np.linalg.norm(diff)))
            self.max_rise[name] = max(self.max_rise[name], float(diff[2]))
        self.frames.append(dict(t_s=time, phase=phase, pose=np.asarray(pose, dtype=float).tolist(),
                                active=active, held=held,
                                stored=list(stored), tip_m=None if tip is None else tip.tolist(),
                                balls={name: pos.tolist() for name, pos in points.items()},
                                basket=self.basket.get_transforms()[0].tolist()))


def make_stage():
    from pxr import Gf, PhysxSchema, Usd, UsdGeom, UsdPhysics
    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageMetersPerUnit(stage, 1.)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    stage.OverridePrim("/World/Field").GetReferences().AddReference(str(COMPETITION_FIELD))
    scene = UsdPhysics.Scene.Define(stage, "/World/PhysicsScene")
    scene.CreateGravityDirectionAttr(Gf.Vec3f(0, 0, -1))
    scene.CreateGravityMagnitudeAttr(9.81)
    PhysxSchema.PhysxSceneAPI.Apply(scene.GetPrim()).CreateTimeStepsPerSecondAttr(round(1/PUSH_DT))
    pusher = UsdGeom.Xform.Define(stage, "/World/Pusher")
    pusher.AddTranslateOp().Set(Gf.Vec3d(*PUSH_POINTS[0], 0.))
    UsdPhysics.RigidBodyAPI.Apply(pusher.GetPrim()).CreateKinematicEnabledAttr(True)
    shell = UsdGeom.Cube.Define(stage, "/World/Pusher/Shell")
    shell.CreateSizeAttr(1.)
    shell.AddTranslateOp().Set(Gf.Vec3d(0, .006, .057))
    shell.AddScaleOp().Set(Gf.Vec3f(.673, .675, .110))
    UsdPhysics.CollisionAPI.Apply(shell.GetPrim())
    for prim in stage.Traverse():
        if prim.HasAPI(UsdPhysics.CollisionAPI):
            contact = PhysxSchema.PhysxCollisionAPI.Apply(prim)
            contact.CreateRestOffsetAttr(0.)
            contact.CreateContactOffsetAttr(.002)
    return stage


def push(physics, car, trace):
    tick = 1

    def step(point):
        nonlocal tick
        target = np.array([[*point, 0., 0., 0., 0., 1.]], dtype=np.float32)
        car.set_kinematic_targets(target, physics.indices)
        physics.engine.simulate(PUSH_DT, tick*PUSH_DT)
        physics.engine.fetch_results()
        tick += 1

    for _ in range(round(1/PUSH_DT)):
        step(PUSH_POINTS[0])
    start_tick = tick
    trace.record(0., "align", [*PUSH_POINTS[0], 90.])
    for phase, left, right in zip(PUSH_PHASES, PUSH_POINTS, PUSH_POINTS[1:]):
        count = max(1, math.ceil(1.5*np.linalg.norm(right-left)/(PUSH_SPEED*PUSH_DT)))
        for i in range(1, count+1):
            f = i/count
            step(left + (3*f*f - 2*f*f*f)*(right-left))
            if (tick-start_tick) % round(.02/PUSH_DT) == 0:
                trace.record((tick-start_tick)*PUSH_DT, phase, [*car.get_transforms()[0, :2], 90.])
    for _ in range(round(3./PUSH_DT)):
        step(PUSH_POINTS[-1])
        if (tick-start_tick) % round(.02/PUSH_DT) == 0:
            trace.record((tick-start_tick)*PUSH_DT, "settle_push", [*PUSH_POINTS[-1], 90.])
    trace.record((tick-start_tick)*PUSH_DT, "settle_push", [*PUSH_POINTS[-1], 90.])
    parked = np.array([[*PUSH_POINTS[-1], 5., 0., 0., 0., 1.]], dtype=np.float32)
    car.set_transforms(parked, physics.indices)
    car.set_kinematic_targets(parked, physics.indices)
    physics.tick = round(tick*PUSH_DT/DT) + 1


def run(engine, tensor, plan, library, report, trace_holder):
    physics = FieldPhysics(engine, tensor, TARGETS)
    physics.verify_timeout_s = report["settle_timeout_s"]
    balls = {name: tensor.create_rigid_body_view(f"/World/Field/Supplies/{name}") for name in RED}
    if any(view.count != 1 for view in balls.values()):
        raise RuntimeError("Expected all 15 red supplies at stage start")
    car = tensor.create_rigid_body_view("/World/Pusher")
    trace = Trace(balls, physics.basket)
    trace_holder.append(trace)
    push(physics, car, trace)
    report["push_end_xyz_m"] = trace.frames[-1]["balls"]
    report["push_max_shift_mm"] = dict(trace.max_shift)
    report["push_max_rise_mm"] = dict(trace.max_rise)
    report["push_end_basket_shift_mm"] = 1000*float(np.linalg.norm(
        np.asarray(trace.frames[-1]["basket"][:3]) - trace.frames[0]["basket"][:3]))
    if any(trace.max_shift[n] > UNTOUCHED_LIMIT*1000 for n in set(RED)-PUSHED):
        raise RuntimeError("An unintended red ball shifted during the push")
    if any(np.linalg.norm(trace.positions()[n] - trace.initial[n]) < .05 for n in PUSHED):
        raise RuntimeError("A designated ball was not moved by at least 50 mm")
    if any(np.linalg.norm(balls[n].get_velocities()[0, :3]) > .01 for n in set(RED)-PUSHED):
        raise RuntimeError("An untouched ball still moves after the push")
    print("OPENING PUSH VERIFIED", flush=True)
    clearance = Clearance(library, balls, physics.basket)
    report["clearance"] = clearance.checked
    start_tick = physics.tick
    start_time = trace.frames[-1]["t_s"]

    def observe(p):
        if p.stored and not all(p.inside(name, p.basket_pose()) for name in p.stored):
            raise RuntimeError("Previously stored supply left the basket")
        if (p.tick - start_tick) % 10 == 0:
            trace.record(start_time + (p.tick-start_tick)*DT, p.phase or "settle_push",
                         plan["start"] if p.base_pose is None else p.base_pose,
                         p.active, p.held, p.stored, p.tip)

    physics.observe = observe
    for item in replay(physics, plan, plan["release_sites"], library, .1,
                       drive_guard=clearance.drive, arm_guard=clearance.arm):
        item["t_s"] = start_time + (physics.tick-start_tick)*DT
        report["releases"].append(item)
        print("OPENING RELEASE", json.dumps(item), flush=True)
    trace.record(start_time + (physics.tick-start_tick)*DT, "complete", physics.base_pose,
                 stored=physics.stored, tip=physics.tip)
    report["preserved_max_shift_mm"] = {name: trace.max_shift[name] for name in RED
                                       if name not in PUSHED and name not in TARGETS}
    if any(shift > UNTOUCHED_LIMIT*1000 for shift in report["preserved_max_shift_mm"].values()):
        raise RuntimeError("A preserved ball shifted during the four-ball run")
    report["final_basket_local_xyz_m"] = {name: physics.point_in_basket(name, physics.basket_pose()).tolist()
                                           for name in TARGETS}
    report["simulated_s"] = trace.frames[-1]["t_s"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--plan", type=Path, default=PLAN)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--settle-timeout-s", type=float, default=4.,
                        help="Maximum wait after each release for stable containment")
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    try:
        validate_route(plan)
    except ValueError as error:
        parser.error(str(error))
    if not math.isfinite(args.settle_timeout_s) or args.settle_timeout_s <= 0.:
        parser.error("--settle-timeout-s must be positive and finite")
    args.output.mkdir(parents=True, exist_ok=True)
    report = dict(success=False, same_stage=True, push_step_ms=PUSH_DT*1000, replay_step_ms=DT*1000,
                  contact_offset_mm=2., motion="push proxy; then CAD-checked planned base and arm",
                  catcher="imposed ball center after capture; free dynamic ball after release",
                  sample_interval_ms=20, untouched_limit_mm=UNTOUCHED_LIMIT*1000,
                  settle_timeout_s=args.settle_timeout_s, releases=[])
    trace = []
    app = start_app(cpu_threads=4)
    try:
        from omni.physics.tensors import create_simulation_view
        from omni.physx import get_physx_simulation_interface
        from pxr import UsdUtils

        stage = make_stage()
        cache = UsdUtils.StageCache.Get()
        cache_id = cache.Insert(stage)
        engine = get_physx_simulation_interface()
        if not engine.attach_stage(cache_id.ToLongInt()):
            raise RuntimeError("Could not attach PhysX stage")
        try:
            engine.simulate(PUSH_DT, 0.)
            engine.fetch_results()
            tensor = create_simulation_view("numpy", stage_id=cache_id.ToLongInt())
            run(engine, tensor, plan, args.library, report, trace)
            report["success"] = True
        finally:
            engine.detach_stage()
            cache.Erase(cache_id)
    except Exception as error:
        report["failure"] = str(error)
        print(f"OPENING FAILED: {error}", flush=True)
    finally:
        (args.output/"summary.json").write_text(json.dumps(report, indent=2) + "\n")
        if trace:
            with (args.output/"trace.jsonl").open("w") as stream:
                for frame in trace[0].frames:
                    stream.write(json.dumps(frame, separators=(",", ":")) + "\n")
        app.close(exit_code=int(not report["success"]))


if __name__ == "__main__":
    main()
