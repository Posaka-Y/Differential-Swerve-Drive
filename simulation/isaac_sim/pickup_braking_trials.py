"""RGB target association and stopping clearance with the grounded PhysX drivetrain."""
import argparse
from contextlib import closing
import json
import traceback
from itertools import product
from functools import lru_cache
import math
from pathlib import Path

import cv2
import numpy as np
from scipy.spatial.transform import Rotation

from perception.ak_camera import distort
from ball_pickup import Frame, floor_candidates, nearest_candidate, target_matches
from drive import DEFAULT_LIBRARY, DEFAULT_URDF, LOWERED_LIDAR_ASSET, open_bench, start_app
from keyboard_arm import KeyboardArm
from keyboard_drive import KEYBOARD_BENCH_SETTINGS, ParallelSteering
from upper_camera import CAMERA_TO_LINK_USD, DIAGONAL_FOV_DEG
from upper_motion import LINKS

RADIUS = .0325
DT = .001
FRAME_TICKS = 50
LAG_TICKS = 50
WIDTH, HEIGHT = 672, 380
FOCAL = math.hypot(WIDTH, HEIGHT)/(2*math.tan(math.radians(DIAGONAL_FOV_DEG)/2))
MOUNT = np.asarray(CAMERA_TO_LINK_USD).reshape(4,4).T
# In the initial level CAD frame the robot drives towards -Y.
BALLS = np.array([[0.,-1.40,RADIUS],[.165,-1.43,RADIUS]])
WOOD = np.array([[.14,-1.393,0.],[.22,-1.355,.125]])
LIMIT_Y = -1.49


def camera_frame(link, now):
    """Depth test each sphere pixel against the nearer face of the timber box."""
    camera = link @ MOUNT
    eye, rotation = camera[:3,3], camera[:3,:3]
    rgb = np.full((HEIGHT,WIDTH,3), 44, np.uint8)
    corners = np.array(list(product(*zip(*WOOD))))
    local = (corners-eye) @ rotation
    if np.all(local[:,2] < -.001):
        outline = local[:,:2]/-local[:,2,None]*[FOCAL,-FOCAL]+[(WIDTH-1)/2,(HEIGHT-1)/2]
        cv2.fillConvexPoly(rgb,cv2.convexHull(np.rint(outline).astype(np.int32)),(135,100,66))
    fractions = []
    for ball in BALLS:
        x,y,z = rotation.T @ (ball-eye)
        if z >= -RADIUS:
            fractions.append(0.)
            continue
        # Project a containing camera-aligned cube; only cast rays inside its bounds.
        corners = np.array([(x+a,y+b,z+c) for a in (-RADIUS,RADIUS)
                            for b in (-RADIUS,RADIUS) for c in (-RADIUS,RADIUS)])
        uv = corners[:,:2]/-corners[:,2,None]*[FOCAL,-FOCAL]+[(WIDTH-1)/2,(HEIGHT-1)/2]
        low = np.maximum(0,np.floor(uv.min(axis=0)).astype(int))
        high = np.minimum([WIDTH,HEIGHT],np.ceil(uv.max(axis=0)).astype(int)+1)
        if np.any(high <= low):
            fractions.append(0.)
            continue
        v,u = np.mgrid[low[1]:high[1],low[0]:high[0]]
        rays = np.stack(((u-(WIDTH-1)/2)/FOCAL,((HEIGHT-1)/2-v)/FOCAL,
                         -np.ones_like(v)),axis=-1) @ rotation.T
        offset = eye-ball
        a = np.sum(rays*rays,axis=-1)
        b = rays @ offset
        disc = b*b-a*(offset@offset-RADIUS**2)
        sphere = (disc>=0) & (b<0)
        depth = (-b-np.sqrt(np.maximum(disc,0)))/a
        with np.errstate(divide='ignore'):
            t0,t1 = (WOOD[0]-eye)/rays,(WOOD[1]-eye)/rays
        first = np.minimum(t0,t1).max(axis=-1)
        last = np.maximum(t0,t1).min(axis=-1)
        wood = (first<=last) & (last>0) & (first<depth)
        patch = rgb[low[1]:high[1],low[0]:high[0]]
        patch[sphere & ~wood] = (235,12,12)
        patch[sphere & wood] = (135,100,66)
        fractions.append(float(np.count_nonzero(sphere & wood)/max(1,sphere.sum())))
    return Frame(distort(rgb),now,link), fractions


def base_transform(art):
    pose = art.get_root_transforms()[0]
    result = np.eye(4)
    result[:3,:3] = Rotation.from_quat(pose[3:]).as_matrix()
    result[:3,3] = pose[:3]
    return result


@lru_cache(maxsize=1)
def link_boxes(names):
    from arm_collision import visual_triangles
    from camp_deposit_bench import mesh_boxes
    from pxr import Usd, UsdGeom, UsdPhysics
    from upper_motion import link_paths

    stage = Usd.Stage.Open(str(LOWERED_LIDAR_ASSET))
    paths = link_paths(stage.GetDefaultPrim().GetPath())
    cache = UsdGeom.XformCache()
    ids, centers, halves = [], [], []
    for prim in stage.Traverse():
        if not prim.HasAPI(UsdPhysics.RigidBodyAPI) or prim.GetName() not in names:
            continue
        try:
            vertices, triangles = visual_triangles(prim,cache)
        except ValueError as error:
            if 'No visual mesh' not in str(error):
                raise
            continue
        c,h = mesh_boxes(vertices,triangles)
        idx = names.index(prim.GetName())
        centers.extend(c)
        halves.extend(h)
        ids.extend([idx]*len(c))
    body = KeyboardArm(DEFAULT_URDF,LOWERED_LIDAR_ASSET).body
    proxies = [('base_link',box) for box in body.chassis_keepouts.values()]
    proxies.extend(body.moving_proxies.values())
    for name,box in proxies:
        ids.append(names.index(paths[name].name))
        centers.append(box.center)
        halves.append(np.abs(box.axes) @ box.half)
    return np.array(ids),np.array(centers),np.array(halves)


def field_box_in_base(bounds, inverse):
    corners = np.array(list(product(*zip(*bounds))))
    pts = corners @ inverse[:3,:3].T + inverse[:3,3]
    return pts.min(axis=0),pts.max(axis=0)


def measured_geometry(art, world_to_field, boxes):
    ids,centers,halves = boxes
    poses = art.get_link_transforms()[0]
    rotations = world_to_field[:3,:3] @ Rotation.from_quat(poses[:,3:]).as_matrix()
    origins = poses[:,:3] @ world_to_field[:3,:3].T + world_to_field[:3,3]
    r = rotations[ids]
    center = np.einsum('ijk,ik->ij',r,centers)+origins[ids]
    half = np.einsum('ijk,ik->ij',np.abs(r),halves)
    boundary = float(np.min(center[:,1]-half[:,1])-LIMIT_Y)
    gaps = np.maximum(WOOD[0]-center-half,center-half-WOOD[1])
    return rotations,origins,boundary,float(np.min(np.max(gaps,axis=1)))


def execute_route(route,arm,driver,world_to_field,boxes,camera_id,ball_index):
    from camp_deposit_bench import CATCHER_BALL

    # Estimated static Z sag at the end of the search hold.
    base_start = world_to_field @ base_transform(driver.bench.articulation)
    sag = arm.target[1]-arm.position()[1]
    margin = math.inf
    error = math.inf
    stable = 0
    for segment,(a,b) in enumerate(zip(route,route[1:])):
        travel = np.abs(b[:3]-a[:3])
        duration = max(.001, float(np.max(1.5*travel/arm.speed)),
                       float(np.max(np.sqrt(6*travel/[2.,.4,.5]))))
        ticks = math.ceil(duration/DT)
        final = segment==len(route)-2
        for i in range(1,ticks+(1000 if final else 1)+1):
            t = min(1.,i/ticks)
            target = a+(b-a)*(t*t*(3-2*t))
            target[1] += sag
            arm.target[:] = np.clip(target,arm.limits[:,0],arm.limits[:,1])
            arm.apply_target()
            driver.step((0.,0.,0.))
            rot,pos,gap,wood = measured_geometry(driver.bench.articulation,world_to_field,boxes)
            margin = min(margin,gap,wood)
            tip = pos[camera_id] + rot[camera_id] @ CATCHER_BALL
            error = float(np.linalg.norm(tip-BALLS[ball_index]))
            stable = stable+1 if final and i>=ticks and error<.005 else 0
            if margin<=0 or stable>=100:
                return dict(tcp_within_5mm=stable>=100, tcp_error_m=error,min_gap_m=margin)
    base_end = world_to_field @ base_transform(driver.bench.articulation)
    return dict(tcp_within_5mm=False,tcp_error_m=error,min_gap_m=margin,
                tcp_delta_m=(tip-BALLS[ball_index]).tolist(),
                base_shift_m=(base_end[:3,3]-base_start[:3,3]).tolist(),
                axes_error=(arm.position()-route[-1]).tolist(),
                predicted_base=base_start.tolist())


def fine_approach(io,arm,driver,world_to_field,boxes,camera_id,target,neighbors):
    """After a safe coarse stop, select a clear parking pose and creep towards it."""
    from pickup_navigation import intersects

    art = driver.bench.articulation
    base = world_to_field @ base_transform(art)
    q = np.clip(arm.position(),arm.limits[:,0],arm.limits[:,1])
    rotations, origins, _, _ = measured_geometry(art,world_to_field,boxes)
    ids, centers, halves = boxes
    r = rotations[ids]
    center = np.einsum('ijk,ik->ij',r,centers)+origins[ids]
    half = np.einsum('ijk,ik->ij',np.abs(r),halves)
    origin = base[:2,3].copy()
    obstacles = [WOOD, [[-4,-4,-1],[4,LIMIT_Y,2]]]
    obstacles.extend((point-RADIUS,point+RADIUS) for point in neighbors)
    # Include the target in the swept check for the high travel pose.
    drive_boxes = obstacles+[(target-RADIUS,target+RADIUS)]
    rectangles = []
    for lo,hi in drive_boxes:
        active = (center[:,2]-half[:,2] <= hi[2]+.01) & (center[:,2]+half[:,2] >= lo[2]-.01)
        if np.any(active):
            low = np.asarray(lo[:2])-(center+half)[active,:2]+origin-.005
            high = np.asarray(hi[:2])-(center-half)[active,:2]+origin+.005
            rectangles.extend(zip(low,high))
    for radius,angle in product((.278,.282,.285,.29,.295), (0,5,-5,10,-10,20,-20,30,-30,40,-40)):
        parking = q.copy()
        parking[0] += math.radians(angle)
        parking[2] = radius
        goal = target[:2] - (base[:3,:3] @ io.ball_local(parking))[:2]
        if any(intersects(origin,goal,lo,hi) for lo,hi in rectangles):
            continue
        future = base.copy()
        future[:2,3] = goal
        inverse = np.linalg.inv(future)
        try:
            io.catcher_route(q,(inverse @ np.r_[target,1])[:3],
                             [field_box_in_base(box,inverse) for box in obstacles])
            delta = goal-origin
            rebound = future.copy()
            rebound[:2,3] -= .022*delta/max(.001,np.linalg.norm(delta))
            returned = np.linalg.inv(rebound)
            io.catcher_route(q,(returned @ np.r_[target,1])[:3],
                             [field_box_in_base(box,returned) for box in obstacles])
            break
        except ValueError:
            continue
    else:
        return dict(result='no clear parking pose')

    direction = goal-origin
    distance = np.linalg.norm(direction)
    if distance < .001:
        return dict(result='no displacement')
    direction /= distance
    forward = float(direction @ -base[:2,1])
    left = float(direction @ base[:2,0])
    minimum = math.inf
    stable = 0
    stopped = False
    zero_commanded = False
    for tick in range(12000):
        pose = world_to_field @ base_transform(art)
        remaining = float((goal-pose[:2,3]) @ direction)
        velocity = float(np.linalg.norm(art.get_root_velocities()[0,:2]))
        rot,pos,boundary,wood = measured_geometry(art,world_to_field,boxes)
        minimum = min(minimum,boundary,wood)
        # Latch a stop if the measured available distance is below the creep reserve.
        if min(boundary,wood) < .005 + .12*velocity:
            stopped = True
        k = 0. if stopped or zero_commanded else float(np.clip(remaining*1.6,-.06,.09))
        threshold = .0015 if zero_commanded else .01
        stable = stable+1 if velocity<threshold and (stopped or zero_commanded or abs(remaining)<.002) else 0
        if stable>=150 and not zero_commanded:
            # A low velocity under position correction can precede a rebound
            # when the drivetrain switches to zero. Stop before using this pose.
            zero_commanded = True
            stable = 0
            k = 0.
        if zero_commanded and stable>=300:
            link = np.eye(4)
            link[:3,:3],link[:3,3] = rot[camera_id],pos[camera_id]
            frame,_ = camera_frame(link,tick*DT)
            observations = floor_candidates(frame,'red',RADIUS)
            matches = target_matches(observations,target)
            report = dict(result='hold', parking_offset_deg=angle,parking_r_m=radius,move_m=float(np.linalg.norm(pose[:2,3]-origin)),
                          min_gap_m=minimum, matches=len(matches), clearance_stop=stopped)
            if len(matches)!=1 or minimum<=0:
                return report
            point = matches[0]
            inverse = np.linalg.inv(pose)
            stops = [WOOD, [[-4,-4,-1],[4,LIMIT_Y,2]]]
            stops.extend((p-RADIUS,p+RADIUS) for p in observations if p is not point)
            bounded = np.clip(arm.position(),arm.limits[:,0],arm.limits[:,1])
            try:
                route = io.catcher_route(bounded,(inverse @ np.r_[point,1])[:3],
                                         [field_box_in_base(box,inverse) for box in stops])
            except ValueError:
                return report
            index = int(np.argmin(np.linalg.norm(BALLS-point,axis=1)))
            if index != int(np.argmin(np.linalg.norm(BALLS-target,axis=1))):
                return dict(**report,swapped=True)
            report['result'] = 'arm path'
            report['arm_motion'] = execute_route(route,arm,driver,world_to_field,boxes,camera_id,index)
            return report
        driver.step((k*forward,k*left,0.))
    return dict(result='alignment timeout',min_gap_m=minimum)


def run(speed, library, phase, execute=False, fine=False):
    from ball_pickup_bench import Bench
    arm = KeyboardArm(DEFAULT_URDF,LOWERED_LIDAR_ASSET)
    arm.home = np.array([math.radians(-270),.195,.26,0.])
    io = Bench(library,.5,'red')
    with (open_bench(LOWERED_LIDAR_ASSET,DEFAULT_LIBRARY,arm=arm,friction=.45,
                     floor_size=8., **(KEYBOARD_BENCH_SETTINGS | {'physics_dt':DT})) as bench,
          closing(ParallelSteering(bench,1200)) as driver):
        art = bench.articulation
        initial = base_transform(art)
        yaw = math.atan2(initial[1,0],initial[0,0])
        world_to_field = np.eye(4)
        world_to_field[:3,:3] = Rotation.from_euler('z',-yaw).as_matrix()
        world_to_field[:2,3] = -(world_to_field[:2,:2] @ initial[:2,3])
        names = tuple(art.shared_metatype.link_names)
        boxes = link_boxes(names)
        camera_id = names.index(LINKS[-2])
        target = None
        pending = None
        braking = False
        stable = 0
        minimum = math.inf
        wood_clearance = math.inf
        zlo,zhi = math.inf,-math.inf
        row = dict(command_m_s=speed, phase_ms=phase, swapped=False, reacquired=False, arm_route=False)
        previous = initial[:2,3]
        brake_travel = 0.
        farthest = 0.
        for tick in range(10001):
            base = world_to_field @ base_transform(art)
            if braking:
                brake_travel += np.linalg.norm(base[:2,3]-previous)
                farthest = max(farthest, np.linalg.norm(base[:2,3]-brake_xy))
            previous = base[:2,3].copy()
            q = arm.position()
            zlo,zhi = min(zlo,q[1]),max(zhi,q[1])
            rotations,origins,gap,wood = measured_geometry(art,world_to_field,boxes)
            link = np.eye(4)
            link[:3,:3],link[:3,3] = rotations[camera_id],origins[camera_id]
            velocity = np.linalg.norm(art.get_root_velocities()[0,:2])
            minimum = min(minimum,gap)
            wood_clearance = min(wood_clearance,wood)
            if pending is not None and tick == pending[0]:
                _,candidates,occlusion,exposure_xy,exposure_link = pending
                pending = None
                if candidates and target is None:
                    target = nearest_candidate(candidates,exposure_xy)
                    braking = True
                    brake_xy = base[:2,3].copy()
                    row.update(exposure_link=exposure_link.tolist(), at_brake_m_s=float(velocity), occluded_fraction=occlusion[1],
                               exposure_base_xy=exposure_xy.tolist(), exposure_candidates=len(candidates),
                               first_target=target.tolist(), chosen=int(np.argmin(np.linalg.norm(BALLS-target,axis=1))),
                               latency_travel_m=float(np.linalg.norm(brake_xy-exposure_xy)))
            if tick % FRAME_TICKS == phase and target is None:
                frame,occlusion = camera_frame(link,tick*DT)
                pending = (tick+LAG_TICKS,floor_candidates(frame,'red',RADIUS),occlusion,base[:2,3].copy(),link.copy())
            if braking:
                stable = stable+1 if velocity < .01 else 0
                if stable >= 150:
                    frame,occlusion = camera_frame(link,tick*DT)
                    candidates = floor_candidates(frame,'red',RADIUS)
                    matches = target_matches(candidates,target)
                    row.update(brake_path_m=float(brake_travel),max_excursion_m=float(farthest),
                               stopped_base_xy=base[:2,3].tolist(), stopped_axes=q.tolist(),
                               stopping_net_m=float(np.linalg.norm(base[:2,3]-brake_xy)),
                               stop_occluded_fraction=occlusion[1], stop_candidates=len(candidates))
                    row['stop_matches'] = len(matches)
                    row['stop_link'] = link.tolist()
                    if len(matches)==1:
                        point = matches[0]
                        index = int(np.argmin(np.linalg.norm(BALLS-point,axis=1)))
                        row.update(reacquired=True,swapped=index!=row['chosen'],
                                   center_error_m=float(np.linalg.norm(point-BALLS[index])))
                        # Bound both fixed scene objects in the stopped, tilted CAD frame.
                        inv = np.linalg.inv(base)
                        obstacles = [WOOD, [[-4,-4,-1],[4,LIMIT_Y,2]]]
                        obstacles.extend((p-RADIUS,p+RADIUS) for p in candidates if p is not point)
                        local = [field_box_in_base(box,inv) for box in obstacles]
                        bounded = np.clip(q,arm.limits[:,0],arm.limits[:,1])
                        if minimum>0 and wood_clearance>0 and np.max(np.abs(q-bounded))<.0001:
                            try:
                                route = io.catcher_route(bounded,(inv @ np.r_[point,1])[:3],local)
                                # The other ball's true location is used only to score the planned path.
                                other = BALLS[1-index]
                                verify = [field_box_in_base((other-RADIUS,other+RADIUS),inv)]
                                row['arm_route'] = all(io.planner.clear(a,b,verify)
                                                       for a,b in zip(route,route[1:]))
                                if execute and row['arm_route'] and index==row['chosen']:
                                    row['arm_motion'] = execute_route(route,arm,driver,world_to_field,
                                                                     boxes,camera_id,index)
                            except ValueError:
                                pass
                        if fine and not row['arm_route'] and minimum>.005 and wood_clearance>.005:
                            row['fine'] = fine_approach(io,arm,driver,world_to_field,boxes,camera_id,
                                                        point,[p for p in candidates if p is not point])
                    break
            driver.step((0.,0.,0.) if braking else (speed,0.,0.))
        row.update(min_boundary_m=minimum,min_timber_box_gap_m=wood_clearance,z_range_m=[zlo,zhi],
                   stopped=stable>=150)
        return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library',type=Path,required=True)
    parser.add_argument('--speeds',type=float,nargs='+',default=[.2,.4,.6,.8,1.0])
    parser.add_argument('--phases',type=int,nargs='+',default=[0])
    parser.add_argument('--fine',action='store_true',help='Try a guarded second approach after a safe coarse stop')
    parser.add_argument('--execute-arm',action='store_true')
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    if any(not math.isfinite(s) or not 0 < s <= 4.273 for s in args.speeds):
        parser.error('speeds must be positive and within 4.273 m/s')
    if any(not 0 <= phase < FRAME_TICKS for phase in args.phases):
        parser.error('frame phase must be in 0..49 ms')
    app = start_app()
    status = 1
    try:
        rows = []
        for speed,phase in product(args.speeds,args.phases):
            rows.append(run(speed,args.library,phase,args.execute_arm,args.fine))
            print(speed,phase,'stopped',rows[-1]['stopped'],'arm route',rows[-1]['arm_route'],flush=True)
            args.output.write_text(json.dumps(rows,indent=2,allow_nan=False)+'\n')
        status = 0
    except Exception:
        traceback.print_exc()
        raise
    finally:
        app.close(exit_code=status)


if __name__ == '__main__':
    main()
