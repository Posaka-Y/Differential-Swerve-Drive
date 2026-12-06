"""Field-model bench for the stationary camp deposit portion of the opening strategy."""
import argparse
import ctypes as ct
from dataclasses import dataclass
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from scipy.optimize import root
from pxr import Usd, UsdGeom, UsdPhysics

from arm_collision import visual_triangles
from camp_deposit import CampDeposit, Observation, Phase
from drive import LOWERED_LIDAR_ASSET as DEFAULT_ASSET, DEFAULT_URDF
from keyboard_arm import KeyboardArm
from plan_arm_tip import Planner, Pose
from upper_motion import LINKS, link_paths


FIELD = Path(__file__).parent / "fields/kantou_haru_robocon_2027.usda"
RADIUS, RIM, HEIGHT = .0325, .1475, .350
# The mount frame is at the top of the printed housing, +X down the cup.
# The measured distance from this face to the bottom of the held ball is 109 mm.
CATCHER_MOUNT = ET.parse(DEFAULT_URDF).find("./joint[@name='vortex_catcher_mount']/origin")
CATCHER_BALL = np.fromstring(CATCHER_MOUNT.get("xyz"), sep=" ") + np.array([.109 - RADIUS, 0., 0.])
BASE_Z = .085
MARGIN = .005
DT = .01
CARRY = np.array([math.radians(-200), .085, .18, 0.])


def yaw_matrix(yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    return np.array([[c, -s, 0.], [s, c, 0.], [0., 0., 1.]])


def mesh_boxes(vertices, faces):
    triangles = vertices[faces]
    groups, ids = np.unique(np.floor(triangles.mean(axis=1)/.10), axis=0, return_inverse=True)
    lo = np.full((len(groups), 3), np.inf)
    hi = -lo.copy()
    np.minimum.at(lo, ids, triangles.min(axis=1))
    np.maximum.at(hi, ids, triangles.max(axis=1))
    return (lo+hi)/2, (hi-lo)/2


class RobotBounds:
    """Conservative per-link boxes covering every visual triangle, including wheels."""
    def __init__(self):
        robot = Usd.Stage.Open(str(DEFAULT_ASSET))
        cache = UsdGeom.XformCache()
        paths = link_paths(robot.GetDefaultPrim().GetPath())
        base_inv = cache.GetLocalToWorldTransform(robot.GetPrimAtPath(paths["base_link"])).GetInverse()
        self.links = {}
        fixed = []
        for prim in robot.Traverse():
            if not prim.HasAPI(UsdPhysics.RigidBodyAPI):
                continue
            try:
                pts, faces = visual_triangles(prim, cache)
            except ValueError as err:
                if "No visual mesh" not in str(err):
                    raise
                continue
            name = next((k for k in LINKS[1:] if paths[k] == prim.GetPath()), None)
            if name:
                self.links[name] = mesh_boxes(pts, faces)
            else:
                m = np.asarray(cache.GetLocalToWorldTransform(prim)*base_inv)
                fixed.append(mesh_boxes(pts@m[:3,:3]+m[3,:3], faces))
        self.fixed = tuple(np.concatenate(a) for a in zip(*fixed))

    def boxes(self, frames, rot, xyz, fixed=False):
        if fixed:
            a, b = self.fixed
            return a@rot.T+xyz, b@np.abs(rot).T
        result = []
        for name,(a,b) in self.links.items():
            m = frames[name]
            r = rot@m[:3,:3]
            result.append((a@r.T + rot@m[:3,3]+xyz, b@np.abs(r).T))
        return tuple(np.concatenate(items) for items in zip(*result))


class Field:
    def __init__(self):
        self.stage = Usd.Stage.Open(str(FIELD))
        cache = UsdGeom.XformCache()
        def positions(group):
            return {p.GetName():np.array(cache.GetLocalToWorldTransform(p).ExtractTranslation())
                    for p in self.stage.GetPrimAtPath("/Field/"+group).GetChildren()}
        self.camps = positions("Baskets")
        self.supplies = positions("Supplies")
        bbox = UsdGeom.BBoxCache(0,[UsdGeom.Tokens.default_])
        self.walls = []
        for p in self.stage.GetPrimAtPath("/Field/Timber").GetChildren():
            box = bbox.ComputeWorldBound(p).ComputeAlignedRange()
            self.walls.append((np.array(box.GetMin()), np.array(box.GetMax())))

        # The four frame members enclose each inaccessible bay. A pose fully
        # inside the walls would pass surface-only intersection checks.
        for bay in range(1,4):
            ends = [bbox.ComputeWorldBound(self.stage.GetPrimAtPath(
                f"/Field/Timber/Bay{bay}_{side}")).ComputeAlignedRange() for side in ("South","North")]
            self.walls.append((np.array(ends[0].GetMin()),np.array(ends[1].GetMax())))

    def clear(self, boxes, removed, margin=MARGIN):
        c,e = boxes
        lo,hi = c-e-margin,c+e+margin
        for a,b in self.walls:
            if np.any(np.all((lo <= b) & (hi >= a),axis=1)):
                return False
        for pos in self.camps.values():
            radial = np.maximum(np.maximum(lo[:,:2]-pos[:2],pos[:2]-hi[:,:2]),0)
            if np.any((np.sum(radial*radial,axis=1)<=RIM**2)&(hi[:,2]>=0)&(lo[:,2]<=HEIGHT)):
                return False
        for key,pos in self.supplies.items():
            if key not in removed:
                d = np.maximum(np.maximum(lo-pos,pos-hi),0)
                if np.any(np.sum(d*d,axis=1) <= RADIUS**2):
                    return False
        return True


@dataclass
class Dock:
    xyz: np.ndarray
    rotation: np.ndarray


def select_dock(field, bounds, team, removed):
    # Camp lies 540 mm along chassis +X. Search parking headings, keeping
    # timber, baskets and supplies on the floor in the clearance calculation.
    camp = field.camps[team+"Camp"]
    for heading in range(0,360,5):
        rot = yaw_matrix(math.radians(heading))
        xyz = camp+rot@np.array([-.540,0,BASE_Z])
        if field.clear(bounds.boxes(None,rot,xyz,fixed=True),removed):
            return Dock(xyz,rot)
    raise ValueError("No clear parking pose; request a new approach")


class CatcherPlanner:
    def ball_local(self, q):
        frame = self.body.world(q)[LINKS[-2]]
        return frame[:3,:3] @ CATCHER_BALL + frame[:3,3]

    def catcher_route(self, q, target, boxes=()):
        # Map the catcher goal to a joint pose, then pass the equivalent tool
        # target to the existing collision-checked upper-board planner.
        goal = root(lambda axes: self.ball_local(np.r_[axes, q[3]]) - target, q[:3])
        if not goal.success:
            raise ValueError("Unreachable catcher target")
        gripper = self.body.world(np.r_[goal.x, q[3]])[LINKS[-1]][:3,3]
        route = self.planner.plan(q,gripper,boxes)
        if route and np.linalg.norm(self.ball_local(route[-1]) - target) > 3e-6:
            raise ValueError("Catcher target mismatch")
        if not route:
            raise ValueError("Arm planner rejected deposit waypoint")
        return route


class Motion(CatcherPlanner):
    def __init__(self, library, field, bounds, dock):
        self.planner = Planner(library)
        self.body = KeyboardArm(DEFAULT_URDF,DEFAULT_ASSET).body
        self.field,self.bounds,self.dock = field,bounds,dock
        self.speed = (ct.c_float*3)(.9,.10,.12)
        self.accel = (ct.c_float*3)(2.,.4,.5)
        lib = self.planner.lib
        lib.arm_segment_duration.argtypes = [Pose,Pose,ct.c_float*3,ct.c_float*3]
        lib.arm_segment_duration.restype = ct.c_float
        lib.arm_segment_sample.argtypes = [Pose,Pose,ct.c_float,ct.c_float,ct.POINTER(Pose)]
        lib.arm_segment_sample.restype = ct.c_bool

    def ball_world(self, q):
        return self.dock.rotation @ self.ball_local(q) + self.dock.xyz

    def path(self, q, target, removed, held):
        route = self.catcher_route(q, target)
        for a,b in zip(route,route[1:]):
            # Midpoint boxes enlarged by a bound on every point's displacement
            # over this interval certify clearance between samples as well.
            delta = np.abs(b-a)
            travel = self.body.rotation_radius*delta[0]+delta[1:].sum()
            n = max(1,math.ceil(travel/.012))
            margin = MARGIN + travel/(2*n)
            for j in range(n):
                mid = a+(b-a)*((j+.5)/n)
                c,e = self.bounds.boxes(self.body.world(mid),self.dock.rotation,self.dock.xyz)
                if held:
                    c=np.vstack((c,self.ball_world(mid)))
                    e=np.vstack((e,[RADIUS]*3))
                if not self.field.clear((c,e),removed,margin):
                    raise ValueError(f"Field or payload clearance rejected target {target} at {mid}")
        return route

    def samples(self, route):
        for a,b in zip(route,route[1:]):
            start,end = Pose(*a),Pose(*b)
            duration = self.planner.lib.arm_segment_duration(start,end,self.speed,self.accel)
            if duration < 0:
                raise ValueError("Invalid segment duration")
            count = max(1,math.ceil(duration/DT))
            for i in range(1,count+1):
                sample = Pose()
                if not self.planner.lib.arm_segment_sample(start,end,duration,min(i*DT,duration),ct.byref(sample)):
                    raise ValueError("Segment sampling failed")
                yield sample.array()


def numbers(values):
    return " ".join(str(float(x)) for x in values)


class DropPhysics:
    """Continuous ball and basket dynamics. Import the relevant USD colliders into MuJoCo."""
    def __init__(self, field, team, balls):
        import mujoco as mj
        self.mj = mj
        self.team = team
        root = ET.Element("mujoco")
        ET.SubElement(root,"option",timestep=".002",gravity="0 0 -9.81",integrator="implicitfast")
        assets = ET.SubElement(root,"asset")
        world = ET.SubElement(root,"worldbody")
        ET.SubElement(world,"geom",type="plane",size="4 4 .01",friction=".60 .01 .001")
        camp = field.stage.GetPrimAtPath("/Field/Baskets/"+team+"Camp")
        bucket = ET.SubElement(world,"body",name="camp",pos=numbers(field.camps[team+"Camp"]))
        ET.SubElement(bucket,"freejoint")
        colliders = list(camp.GetChild("Colliders").GetChildren())
        for prim in colliders:
            kw = {"mass":str(UsdPhysics.MassAPI(camp).GetMassAttr().Get()/len(colliders))}
            if prim.IsA(UsdGeom.Cylinder):
                cyl = UsdGeom.Cylinder(prim)
                centre = UsdGeom.Xformable(prim).GetLocalTransformation().ExtractTranslation()
                ET.SubElement(bucket,"geom",type="cylinder",pos=numbers(centre),
                              size=numbers([cyl.GetRadiusAttr().Get(),cyl.GetHeightAttr().Get()/2]),**kw)
            else:
                name = prim.GetName()
                vertices = np.array(UsdGeom.Mesh(prim).GetPointsAttr().Get())
                ET.SubElement(assets,"mesh",name=name,vertex=numbers(vertices.ravel()))
                ET.SubElement(bucket,"geom",type="mesh",mesh=name,**kw)
        ET.SubElement(world,"body",name="cup",mocap="true")
        eq = ET.SubElement(root,"equality")
        for name in balls:
            prim = field.stage.GetPrimAtPath("/Field/Supplies/"+name)
            sphere = ET.SubElement(world,"body",name=name,pos=numbers(field.supplies[name]))
            ET.SubElement(sphere,"freejoint",name=name)
            radius = UsdGeom.Sphere(prim.GetChild("Collider")).GetRadiusAttr().Get()
            assert math.isclose(radius,RADIUS,abs_tol=1e-6)
            ET.SubElement(sphere,"geom",type="sphere",size=str(radius),
                          mass=str(UsdPhysics.MassAPI(prim).GetMassAttr().Get()),friction=".5 .01 .001")
            ET.SubElement(eq,"weld",name=name,body1="cup",body2=name,active="false",
                          relpose="0 0 0 1 0 0 0",solref=".005 1")
        self.model = mj.MjModel.from_xml_string(ET.tostring(root,encoding="unicode"))
        self.data = mj.MjData(self.model)
        self.held = None
        mj.mj_forward(self.model,self.data)

    def accept_carried(self, name, xyz):
        # Boundary to the upstream collection/drive action. Its duration is excluded.
        if self.held is not None:
            raise ValueError("Already holding a supply")
        self.data.mocap_pos[0] = xyz
        self.data.joint(name).qpos[:3] = xyz
        self.data.joint(name).qvel[:] = 0
        self.data.eq_active[self.model.equality(name).id] = True
        self.held = name
        self.mj.mj_forward(self.model,self.data)

    def release(self):
        self.data.eq_active[self.model.equality(self.held).id] = False
        self.held = None

    def advance(self, cup):
        last = self.data.mocap_pos[0].copy()
        for fraction in (.2,.4,.6,.8,1.):
            self.data.mocap_pos[0] = last+fraction*(cup-last)
            self.mj.mj_step(self.model,self.data)
        self.mj.mj_forward(self.model,self.data)

    def local_ball(self, name):
        camp = self.data.body("camp")
        return camp.xmat.reshape(3,3).T@(self.data.body(name).xpos-camp.xpos)

    def contained(self, name):
        p = self.local_ball(name)
        # Full vertical and horizontal projections (rule 2.00, definition of storage).
        inner = RIM*math.cos(math.pi/32)
        return (p[2]-RADIUS >= 0 and p[2]+RADIUS <= HEIGHT and
                np.linalg.norm(p[:2])+RADIUS <= inner)


def run(team, count, library, field, bounds, record=None):
    balls = [f"{team}{i:02}" for i in range(10,10+count)]
    camp = field.camps[team+"Camp"]
    dock = select_dock(field,bounds,team,{balls[0]})
    motion = Motion(library,field,bounds,dock)
    physics = DropPhysics(field,team,balls)
    seq = CampDeposit(team)
    q = CARRY.copy()
    removed = set()
    report = []
    for name in balls:
        removed.add(name)
        physics.accept_carried(name,motion.ball_world(q))
        start = physics.data.time
        if not seq.begin(name,Observation(start,True,True,name)):
            raise RuntimeError("Supply handoff rejected")
        if record:
            record(physics, seq, q, dock, motion)
        paths = {}
        waypoint = q
        local_camp = dock.rotation.T@(camp-dock.xyz)
        carry = motion.ball_local(CARRY)
        for phase,target in seq.waypoints(local_camp,carry,.110,.397).items():
            if phase == Phase.RETRACT:
                # Reverse the cleared approach before lowering to handoff height.
                paths[phase] = list(reversed(paths[Phase.ABOVE_CAMP])) + list(reversed(paths[Phase.LIFT]))[1:]
            else:
                paths[phase] = motion.path(waypoint,target,removed,phase in (Phase.LIFT,Phase.ABOVE_CAMP,Phase.LOWER))
            waypoint = paths[phase][-1]
        samples = iter(())
        previous = None
        release_time = None
        while seq.phase not in (Phase.DONE,Phase.FAULT):
            phase = seq.phase
            if phase != previous and phase in paths:
                samples = iter(motion.samples(paths[phase]))
            previous = phase
            next_q = next(samples,None)
            stopped = next_q is None
            if not stopped:
                q = next_q
            physics.advance(motion.ball_world(q))
            actual = physics.data.body(name).xpos
            local = physics.local_ball(name)
            speed = np.linalg.norm(physics.data.joint(name).qvel[:3])
            camp_pose = physics.data.body("camp")
            # Abort if the movable camp leaves the planned clearance envelope.
            upright = camp_pose.xmat.reshape(3,3)[2,2] > math.cos(.005)
            permitted = upright and np.linalg.norm(camp_pose.xpos-camp) < .002
            over = (np.linalg.norm(local[:2])+RADIUS+MARGIN < RIM-.005 and
                    local[2]-RADIUS > HEIGHT+MARGIN and speed < .015)
            contained = False
            if seq.phase == Phase.VERIFY and physics.contained(name):
                c,e = bounds.boxes(motion.body.world(q),dock.rotation,dock.xyz)
                separation = np.linalg.norm(np.maximum(np.abs(actual-c)-e,0),axis=1)
                contained = np.all(separation > RADIUS+MARGIN)
            obs = Observation(physics.data.time,permitted,True,physics.held,stopped,stopped,
                              over,name if contained else None,speed < .025)
            if seq.tick(obs):
                release_time = physics.data.time
                physics.release()
            if record:
                record(physics, seq, q, dock, motion)
            if not all(physics.contained(stored) for stored in seq.stored):
                raise RuntimeError(f"Stored supply left camp: {[(k,physics.local_ball(k)) for k in seq.stored]}")
        if seq.phase == Phase.FAULT:
            raise RuntimeError(f"{team} {name}: {seq.reason}, {seq.events[-3:]}")
        confirm_time = next(t for t,b,event in seq.events if b == name and event == "RAISE")
        report.append(dict(ball=name,release_s=release_time,stored_s=confirm_time,
                           retracted_s=physics.data.time,cycle_s=physics.data.time-start))
    return dict(team=team,park_xyz_m=dock.xyz.tolist(),
                yaw_deg=math.degrees(math.atan2(dock.rotation[1,0],dock.rotation[0,0])),
                stored=len(seq.stored),balls=report,events=seq.events)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library",type=Path,required=True)
    parser.add_argument("--team",choices=["Red","Blue","both"],default="both")
    parser.add_argument("--count",type=int,choices=range(1,5),default=4)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    field,bounds = Field(),RobotBounds()
    teams = ("Red","Blue") if args.team == "both" else (args.team,)
    results = [run(t,args.count,args.library,field,bounds) for t in teams]
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(results,indent=2,allow_nan=False)+"\n")
    for r in results:
        print(r["team"],r["stored"],[round(b["stored_s"],2) for b in r["balls"]])


if __name__ == "__main__":
    main()
