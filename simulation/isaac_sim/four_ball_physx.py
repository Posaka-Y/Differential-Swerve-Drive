"""Replay a planned four-ball route with one PhysX field, basket, and set of balls."""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from drive import start_app
from keyboard_drive import COMPETITION_FIELD

DT = .002
ARM_INTERVAL = .01  # Motion.samples() interval
BASE_Z = .0338
DEFAULT_REMOVED = ("Red02", "Red03", "Red04", "Red06", "Red07", "Red08", "Red09", "Red14", "Red15")


class FieldPhysics:
    def __init__(self, engine, tensor, ball_names, *, camp="RedCamp"):
        from camp_deposit_bench import HEIGHT, MARGIN, RADIUS, RIM

        self.height, self.margin, self.radius, self.rim = HEIGHT, MARGIN, RADIUS, RIM
        self.engine = engine
        self.basket = tensor.create_rigid_body_view(f"/World/Field/Baskets/{camp}")
        self.balls = {name: tensor.create_rigid_body_view(f"/World/Field/Supplies/{name}") for name in ball_names}
        if self.basket.count != 1 or any(view.count != 1 for view in self.balls.values()):
            raise RuntimeError("The native field must contain one basket and the four target balls")
        self.indices = np.array([0], dtype=np.int32)
        self.zero_velocity = np.zeros((1, 6), dtype=np.float32)
        self.last_tip = None
        self.verify_timeout_s = 4.
        self.held = None
        self.tick = 1
        self.observe = None
        self.base_pose = None
        self.phase = None
        self.active = None
        self.stored = []
        self.tip = None

    def step(self, tip=None):
        if tip is not None:
            self.tip = tip
        if self.held is not None:
            view = self.balls[self.held]
            transform = view.get_transforms().copy()
            transform[0, :3] = tip
            view.set_transforms(transform, self.indices)
            view.set_velocities(self.zero_velocity, self.indices)
        self.engine.simulate(DT, self.tick * DT)
        self.engine.fetch_results()
        self.tick += 1
        if self.observe is not None:
            self.observe(self)

    def advance(self, tip):
        start = tip if self.last_tip is None else self.last_tip
        steps = round(ARM_INTERVAL / DT)
        for i in range(1, steps + 1):
            self.step(start + (tip - start) * (i / steps))
        self.last_tip = tip

    def catch(self, name, tip):
        if self.held is not None:
            raise RuntimeError("The catcher already holds a ball")
        center = self.balls[name].get_transforms()[0, :3]
        if np.linalg.norm(center - tip) > .005:
            raise RuntimeError(f"{name} moved away from the catcher: {1000*np.linalg.norm(center-tip):.1f} mm")
        self.held = name
        self.last_tip = tip

    def basket_pose(self):
        return self.basket.get_transforms()[0].copy()

    def point_in_basket(self, name, pose):
        point = self.balls[name].get_transforms()[0, :3]
        return Rotation.from_quat(pose[3:]).inv().apply(point - pose[:3])

    def inside(self, name, pose):
        p = self.point_in_basket(name, pose)
        return (self.radius <= p[2] <= self.height - self.radius
                and np.linalg.norm(p[:2]) + self.radius <= self.rim * math.cos(math.pi / 32))

    def release(self, name, tip, stored, camp_reference):
        if self.held != name:
            raise RuntimeError("Release requested without the expected held ball")
        for _ in range(25):
            self.advance(tip)
        pose = self.basket_pose()
        center = self.point_in_basket(name, pose)
        margin = float(center[2] - self.radius - self.height)
        upright = Rotation.from_quat(pose[3:]).as_matrix()[2, 2] > math.cos(.005)
        if (margin <= self.margin or np.linalg.norm(center[:2]) + self.radius + self.margin >= self.rim - .005
                or np.linalg.norm(pose[:3] - camp_reference) >= .002 or not upright):
            raise RuntimeError(
                f"{name} outside release constraints: vertical {margin*1000:.3f} mm, "
                f"radial position {1000*np.linalg.norm(center[:2]):.3f} mm, "
                f"basket motion {1000*np.linalg.norm(pose[:3]-camp_reference):.3f} mm "
                f"(basket pose {pose.tolist()}, reference {camp_reference.tolist()})"
            )
        self.held = None
        stable_since = None
        for i in range(round(self.verify_timeout_s / DT)):
            self.step()
            pose = self.basket_pose()
            if not all(self.inside(other, pose) for other in stored):
                raise RuntimeError(f"Previously stored supply left the basket during {name}")
            speed = np.linalg.norm(self.balls[name].get_velocities()[0, :3])
            if self.inside(name, pose) and speed < .025:
                if stable_since is None:
                    stable_since = i
                if (i - stable_since + 1) * DT >= .25:
                    return dict(ball=name, settled_s=(i + 1) * DT, rim_clearance_mm=margin * 1000,
                                center_in_basket_m=self.point_in_basket(name, pose).tolist())
            else:
                stable_since = None
        raise RuntimeError(f"{name} did not settle inside the basket within {self.verify_timeout_s:g} s, center={self.point_in_basket(name, pose)}")


def replay(physics, plan, release_sites, library, settle_seconds, drive_guard=None, arm_guard=None):
    from camp_deposit_bench import CARRY, Dock, Field, Motion, yaw_matrix

    field = Field()
    # Use the production arm kinematics and segment timing, with the prechecked poses.
    motion = Motion(library, field, None, None)
    stowed = CARRY.copy()
    stowed[1] = motion.body.limits[1, 1] - 1e-6

    def dock(pose):
        motion.dock = Dock(np.r_[pose[:2], BASE_Z], yaw_matrix(math.radians(pose[2])))
        physics.base_pose = pose

    def arm(route):
        route = np.asarray(route)
        if arm_guard is not None:
            arm_guard(physics, motion.dock, route)
        for q in motion.samples(route):
            physics.advance(motion.ball_world(q))

    def drive(path, stored):
        for left, right in zip(path, path[1:]):
            left, right = np.array(left), np.array(right)
            delta = right - left
            delta[2] = math.remainder(delta[2], 360.)
            duration = max(np.linalg.norm(delta[:2]) / .20, abs(delta[2]) / 45)
            if drive_guard is not None:
                drive_guard(left, right, stored, physics.held, duration)
            n = max(1, math.ceil(duration / ARM_INTERVAL))
            for step in range(1, n + 1):
                dock(left + delta * (step / n))
                physics.advance(motion.ball_world(stowed))

    for _ in range(round(settle_seconds / DT)):
        physics.step()
    camp = physics.basket_pose()[:3].copy()
    first = plan.get("first_ball")
    stored = physics.stored
    start = plan.get("start")
    if first is not None:
        start = [*first["xy_m"], first["yaw_deg"]]
        dock(start)
        floor = np.asarray(first["pickup_angles"])
        high = np.asarray(first["lifted_angles"])
        view = motion.catcher_route(stowed, motion.ball_local(high))
        arm([*view, floor])
        physics.catch("Red10", motion.ball_world(floor))
        arm([floor, high])
        transfer = motion.catcher_route(high, motion.ball_local(first["release_angles"]))
        arm(transfer)
        yield physics.release("Red10", motion.ball_world(transfer[-1]), stored, camp)
        stored.append("Red10")
        arm(list(reversed(transfer)) + list(reversed(view[:-1])))

    for index, stage in enumerate(plan["route"]):
        name = stage["ball"]
        physics.active = name
        empty, loaded = stage["legs"]
        physics.phase = "approach"
        drive(([start] if index == 0 else []) + empty["path"], stored)
        dock(stage["pickup"]["pose"])
        physics.phase = "pickup"
        arm(stage["pickup"]["approach"])
        physics.catch(name, motion.ball_world(stage["pickup"]["approach"][-1]))
        arm(stage["pickup"]["loaded_retreat"])
        physics.phase = "carry"
        drive(loaded["path"], stored)
        dock(stage["deposit"]["pose"])
        route = stage["deposit"]["routes"][release_sites[name]]
        physics.phase = "deposit"
        arm(route)
        physics.phase = "release"
        yield physics.release(name, motion.ball_world(route[-1]), stored, camp)
        stored.append(name)
        physics.phase = "retract"
        arm(list(reversed(route)))

    pose = physics.basket_pose()
    if not all(physics.inside(name, pose) for name in physics.balls):
        raise RuntimeError("One or more balls left the basket by the end of the run")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--release-sites", type=Path, required=True,
                        help="JSON object mapping Red11, Red12, and Red13 to candidate release site IDs")
    parser.add_argument("--library", type=Path, required=True, help="Host build of upper_arm_path")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--contact-offset-mm", type=float,
                        help="Override the stage's automatic contact offset on field colliders")
    parser.add_argument("--settle-seconds", type=float, default=.5)
    parser.add_argument("--stationary-control", action="store_true",
                        help="Measure basket drift in the field with no robot or held ball")
    args = parser.parse_args()
    if not math.isfinite(args.settle_seconds) or args.settle_seconds <= 0:
        parser.error("--settle-seconds must be positive and finite")
    plan = json.loads(args.plan.read_text())
    sites = {k: str(v) for k, v in json.loads(args.release_sites.read_text()).items()}
    ball_names = (["Red10"] if plan.get("first_ball") else []) + [step["ball"] for step in plan["route"]]
    if len(ball_names) != 4 or len(set(ball_names)) != 4:
        parser.error("Expected a plan with four distinct target balls")
    app = start_app(cpu_threads=4)
    status = 1
    releases = []
    failure = None
    stationary = []
    try:
        import omni.physics.tensors
        from omni.physx import get_physx_simulation_interface
        from pxr import Gf, PhysxSchema, Usd, UsdGeom, UsdPhysics, UsdUtils

        stage = Usd.Stage.CreateInMemory()
        UsdGeom.SetStageMetersPerUnit(stage, 1.)
        UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
        field = stage.OverridePrim("/World/Field")
        field.GetReferences().AddReference(str(COMPETITION_FIELD))
        removed = plan.get("absent", DEFAULT_REMOVED)
        if set(removed).intersection(ball_names):
            raise ValueError("The stage cannot remove a ball scheduled for pickup")
        for name in removed:
            stage.GetPrimAtPath(f"/World/Field/Supplies/{name}").SetActive(False)
        scene = UsdPhysics.Scene.Define(stage, "/World/PhysicsScene")
        scene.CreateGravityDirectionAttr(Gf.Vec3f(0, 0, -1))
        scene.CreateGravityMagnitudeAttr(9.81)
        PhysxSchema.PhysxSceneAPI.Apply(scene.GetPrim()).CreateTimeStepsPerSecondAttr(round(1 / DT))
        if args.contact_offset_mm is not None:
            if not math.isfinite(args.contact_offset_mm) or args.contact_offset_mm <= 0:
                raise ValueError("The contact offset must be positive and finite")
            for prim in stage.Traverse():
                if prim.HasAPI(UsdPhysics.CollisionAPI):
                    contact = PhysxSchema.PhysxCollisionAPI.Apply(prim)
                    contact.CreateRestOffsetAttr(0.)
                    contact.CreateContactOffsetAttr(args.contact_offset_mm / 1000.)
        cache = UsdUtils.StageCache.Get()
        cache_id = cache.Insert(stage)
        engine = get_physx_simulation_interface()
        stage_id = cache_id.ToLongInt()
        if not engine.attach_stage(stage_id):
            raise RuntimeError("PhysX could not attach the field stage")
        try:
            engine.simulate(DT, 0.)
            engine.fetch_results()
            tensor = omni.physics.tensors.create_simulation_view("numpy", stage_id=stage_id)
            physics = FieldPhysics(engine, tensor, ball_names)
            if args.stationary_control:
                for t in range(2501):
                    if t in (0, 250, 1000, 2500):
                        stationary.append(dict(t_s=t*DT, basket_xyz_m=physics.basket_pose()[:3].tolist()))
                    physics.step()
                print("PHYSX CONTROL", json.dumps(stationary), flush=True)
            else:
                for result in replay(physics, plan, sites, args.library, args.settle_seconds):
                    releases.append(result)
                    print("PHYSX RELEASE", json.dumps(result), flush=True)
            status = 0
        finally:
            engine.detach_stage()
            cache.Erase(cache_id)
    except Exception as error:
        failure = str(error)
        print(f"PHYSX REPLAY FAILED: {failure}", flush=True)
    finally:
        args.output.write_text(json.dumps(dict(engine="PhysX", step_ms=DT*1000,
                                               base_and_arm="planned kinematic replay",
                                               capture="imposed ball pose while held",
                                               contact_offset_mm=args.contact_offset_mm, initial_settle_s=args.settle_seconds, stationary=stationary,
                                               success=status == 0, releases=releases, failure=failure),
                                          indent=2) + "\n")
        app.close(exit_code=status)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
