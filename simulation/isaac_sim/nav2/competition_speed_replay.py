"""Replay a flying segment of a recorded speed trial past competition-field timber."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
from pxr import Usd, UsdGeom

from directional_replay import constrain
from high_speed_timing import ANGLES, write_scans
from latency_replay import compare
from calibrate_lidar import rotation
from tools.odom.range_calibration import RangeCalibration
from tools.localization.core import Pose, Scan
from tools.localization.ball_candidates import detect_balls, without_ball_returns

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from simulation.isaac_sim.fields import build_kantou_haru_robocon_2027 as field


def cross_section(height, names=None):
    stage = Usd.Stage.Open(str(field.HERE/field.FIELD_NAME))
    bounds = UsdGeom.BBoxCache(0, [UsdGeom.Tokens.default_])
    edges, circles = [], []
    for timber in stage.GetPrimAtPath('/Field/Timber').GetChildren():
        box = bounds.ComputeWorldBound(timber).ComputeAlignedRange()
        x0,y0,z0 = box.GetMin()
        x1,y1,z1 = box.GetMax()
        if z0 <= height <= z1:
            if names is not None:
                names.extend(f"{timber.GetName()}/{side}" for side in ("south","east","north","west"))
            edges.extend([(x0,y0,x1,y0),(x1,y0,x1,y1),(x1,y1,x0,y1),(x0,y1,x0,y0)])
    transforms = UsdGeom.XformCache()
    for group, radius in [('Supplies',np.sqrt(height*(2*field.BALL_RADIUS-height))),
                          ('Baskets',field.radial_point(0, height)[0])]:
        for prim in stage.GetPrimAtPath('/Field/'+group).GetChildren():
            x,y,_ = transforms.GetLocalToWorldTransform(prim).ExtractTranslation()
            circles.append((x,y,radius))
    return edges, circles


def move_bay(edges, names, bay, delta):
    """Rigidly move a named bay or member about its center in a copy of the edges."""
    physical = np.asarray(edges, dtype=float).reshape(-1,2,2).copy()
    selected = np.array([(name.startswith(bay+'_') or name.startswith(bay+'/')) for name in names])
    if not selected.any() or not np.isfinite(delta).all():
        raise ValueError('Expected a known timber bay and a finite offset')
    vertices = physical[selected].reshape(-1,2)
    center = .5*(vertices.min(axis=0)+vertices.max(axis=0))
    physical[selected] = (physical[selected]-center) @ rotation(np.deg2rad(delta[2])).T + center + delta[:2]
    return physical.reshape(-1,4)


def evaluate(source, out, side, begin, duration, noise_seed, outage, initial_error=(0.,0.,0.), lane="side", mapped_faces=False, physical_bay=None, bay_offset=(0.,0.,0.), survey=False, survey_noise_seed=1701, survey_error=None, saved_survey=None, member=None, individual=False, range_bias_m=0., surveyed_only=False, range_correction_m=None, route_members=None, placement_yaw_deg=None):
    m = json.loads(source.read_text())
    dt = m['dt']
    saved_calibration = RangeCalibration.from_metadata(saved_survey or {})
    if range_correction_m is None:
        calibration = saved_calibration
    elif isinstance(range_correction_m, RangeCalibration):
        calibration = range_correction_m
    else:
        calibration = RangeCalibration(range_correction_m)
    if saved_survey and calibration != saved_calibration:
        raise ValueError('Survey and moving scans must use the same range correction')
    if not np.isfinite(range_bias_m):
        raise ValueError('Expected finite simulated range bias')
    if not np.isfinite(outage).all() or not 0 <= outage[0] <= outage[1]:
        raise ValueError('Invalid outage interval')
    first, length = round(begin/dt), round(duration/dt)
    if dt != .001 or first < 0 or length < 200 or first+length >= len(m['truth']):
        raise ValueError('Expected an in-range segment of at least .2 seconds in a 1 ms log')
    def local(key):
        poses = np.array(m[key][first:first+length+1])
        poses[:,:2] = (poses[:,:2]-poses[0,:2]) @ rotation(poses[0,2])
        poses[:,2] -= poses[0,2]
        return poses
    truth, odom = local('truth'), local('f405')
    # Place the measured chord along the side lane. Only the initial placement
    # uses the course geometry. The estimator receives its known starting pose.
    start = np.array([1.43,.65,np.pi/2]) if lane == 'side' else np.array([.5,2.481,0.])
    if placement_yaw_deg is None:
        start[2] -= np.arctan2(truth[-1,1],truth[-1,0])
    elif np.isfinite(placement_yaw_deg):
        start[2] = np.deg2rad(placement_yaw_deg)
    else:
        raise ValueError('Expected finite red-side placement yaw')
    seed = start.copy()
    if side == 'blue':
        seed = np.array([7.-start[0],6.924-start[1],start[2]+np.pi])
    world = truth.copy()
    world[:,:2] = truth[:,:2] @ rotation(seed[2]).T + seed[:2]
    world[:,2] += seed[2]
    if np.any(world[:,:2] < .038) or np.any(world[:,:2] > [6.962,6.886]):
        raise ValueError('Segment leaves the competition field')
    height = .0398
    names = []
    edges,circles = cross_section(height,names)
    if member and (not physical_bay or not member.startswith(physical_bay+'_')):
        raise ValueError('Expected a member of the selected bay')
    physical = move_bay(edges,names,member or physical_bay,bay_offset) if physical_bay else edges
    clearance = min((np.linalg.norm(world[:,:2]-[x,y],axis=1)-radius).min()
                    for x,y,radius in circles)
    for x,y,x1,y1 in physical:
        tangent = np.array([x1-x,y1-y])
        offset = world[:,:2]-[x,y]
        along = np.clip(offset @ tangent/(tangent @ tangent),0,1)
        clearance = min(clearance,np.linalg.norm(offset-along[:,None]*tangent,axis=1).min())
    def interpolate(t, poses, step):
        return np.stack([np.interp(t,np.arange(len(poses))*step,col) for col in poses.T],axis=-1)
    def mask(ranges,end):
        scan = Scan(end-.0125,ANGLES[0],ANGLES[1]-ANGLES[0],.0125/(len(ANGLES)-1),.1,2.,ranges)
        return np.isfinite(without_ball_returns(scan,detect_balls(scan,height,2*field.BALL_RADIUS)).ranges)
    t = np.arange(1,length//100+1)/10
    out.mkdir(parents=True,exist_ok=True)
    write_scans(out,t,0.,noise_seed,7.,seed,lambda t:interpolate(t,world,dt),
                lambda t:interpolate(t,odom[::10],.01),calibration.metadata(),6.924,2.,physical,circles,mask,map_segments=edges,range_bias_m=range_bias_m,range_calibration=calibration)
    with np.load(out/'deskew.npz') as f:
        d = dict(f,enabled=(t<outage[0])|(t>=outage[1]))
    if not d['enabled'].any():
        raise ValueError('No enabled scans')
    initial_error = np.asarray(initial_error)
    d['seed'] = seed + initial_error
    survey_result = None
    if survey:
        from high_speed_timing import MOUNT, wall_scan
        from survey_timber import survey_bay, survey_members
        if not (physical_bay and mapped_faces):
            raise ValueError('Survey requires a named bay and mapped-face replay')
        rng = np.random.default_rng(survey_noise_seed)
        scans = []
        for _ in range(12):
            ranges, valid = wall_scan(np.tile(seed,(len(ANGLES),1)),rng.normal(range_bias_m,.012,len(ANGLES)),
                                      7.,6.924,2.,physical,circles)
            ranges = calibration.apply(ranges)
            scans.append(np.where(valid & (ranges>=.1) & (ranges<=2.),ranges,np.inf))
        survey_pose = d['seed'] if survey_error is None else seed+np.asarray(survey_error)
        mount = np.array([MOUNT,0.,0.])
        if individual:
            offsets = survey_members(edges,names,physical_bay,scans,survey_pose,mount)
            survey_result = dict(bay=physical_bay,members=offsets)
        else:
            offset, count = survey_bay(edges,names,physical_bay,scans,survey_pose,mount)
            survey_result = dict(bay=physical_bay,offset=offset.tolist(),valid_scans=count)
        survey_result.update(calibration.metadata())
    if saved_survey is not None:
        if survey or not mapped_faces:
            raise ValueError('A saved survey requires mapped-face replay without concurrent surveying')
    calibration = survey_result or saved_survey
    if calibration:
        if 'members' in calibration:
            for group, offset in calibration['members'].items():
                edges = move_bay(edges,names,group,offset)
        else:
            edges = move_bay(edges,names,calibration['bay'],calibration['offset'])
    if mapped_faces:
        from timber_faces import TimberFaces
        matcher = TimberFaces(edges)
        if surveyed_only:
            if not calibration or not calibration.get('members'):
                raise ValueError('Restricting faces requires an individual survey')
            matcher.candidate &= np.array([name.split('/')[0] in calibration['members'] for name in names])
        if route_members is not None:
            members = [name.split('/')[0] for name in names]
            if not route_members or set(route_members)-set(members):
                raise ValueError('Expected nonempty route members from the competition map')
            matcher.candidate &= np.isin(members,route_members)
        pose = matcher.replay(d)
    else:
        pose = constrain(d,dict(t=t,amcl=d['odom']),align_heading=True,track_walls=True,
                         trusted_seed=True,align_start=True,heading_window_s=0,join_fragments=True)
    motion=dict(initial=seed,truth=truth,f405=odom,dt=dt)
    score=compare(motion,pose,d['enabled'],50,True)['capture']
    # Score the known-start odometry before the first scan arrives as well.
    first_receipt=round((t[d['enabled']][0]+.05)/dt)
    ticks=np.arange(20,min(first_receipt,len(truth)),10)
    def seed_error(p, tick):
        xy = np.array([p.x,p.y]) @ rotation(d['seed'][2]).T + d['seed'][:2]
        return 1000*np.linalg.norm(xy-world[tick,:2])
    prior_error=[seed_error(Pose(*odom[i]),i) for i in (0,10)]
    for tick in ticks:
        last,previous=(Pose(*odom[tick-k]) for k in (10,20))
        p=last.compose(previous.inverse().compose(last))
        prior_error.append(seed_error(p,tick))
    prior_peak_tick = int(np.argmax(prior_error))*10
    peak_mm, peak_time = score['peak_mm'], score['peak_time_s']
    if prior_error[prior_peak_tick//10] > peak_mm:
        peak_mm, peak_time = prior_error[prior_peak_tick//10], prior_peak_tick*dt
    used_faces = [[names[i] for i in ids] for ids in pose.get('face_ids',[])]
    return dict(survey=survey_result,used_faces=used_faces,center_clearance_m=float(clearance),peak_mm=peak_mm,peak_time_s=peak_time,rank=pose['supported_axes'],
                heading_observed=pose['heading_observed'],
                scan_times_s=t.tolist(),peak_mps=float(np.linalg.norm(np.diff(truth[::10,:2],axis=0),axis=1).max()/.01),
                chord_m=float(np.linalg.norm(truth[-1,:2])),start=seed.tolist(),end=world[-1].tolist())


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('motion',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--lane',choices=['side','trench'],default='side')
    p.add_argument('--side',choices=['red','blue'],required=True)
    p.add_argument('--begin',type=float,default=2.5)
    p.add_argument('--duration',type=float,default=1.2)
    p.add_argument('--noise-seed',type=int,default=834)
    p.add_argument('--outage',type=float,nargs=2,default=(0.,0.))
    p.add_argument('--seed-error',type=float,nargs=3,default=(0.,0.,0.),metavar=('DX_M','DY_M','YAW_DEG'))
    p.add_argument('--mapped-faces',action='store_true',help='Test explicit associations to preselected timber faces')
    p.add_argument('--move-bay',choices=['Bay1','Bay2','Bay3'])
    p.add_argument('--bay-offset',type=float,nargs=3,default=(0.,0.,0.),metavar=('DX_M','DY_M','YAW_DEG'))
    p.add_argument('--survey',action='store_true',help='Estimate the moved bay from 12 separate stationary scans at the jig')
    p.add_argument('--survey-noise-seed',type=int,default=1701)
    p.add_argument('--survey-seed-error',type=float,nargs=3,metavar=('DX_M','DY_M','YAW_DEG'),
                   help='Independent fixture pose error at survey time; defaults to the run seed error')
    p.add_argument('--saved-survey',type=Path,help='Previous replay JSON containing a bay survey')
    p.add_argument('--move-member',help='Limit the physical bay offset to one named timber member')
    p.add_argument('--individual-survey',action='store_true',help='Estimate normal offset and yaw per observed timber member')
    p.add_argument('--range-bias-mm',type=float,default=0.,help='Inject a constant radial offset into stationary and moving scans before range clipping')
    p.add_argument('--surveyed-only',action='store_true',help='Restrict candidates to surveyed members while retaining other timber as occluders')
    p.add_argument('--range-calibration',type=Path,help='JSON estimate from fit_range_bias.py')
    p.add_argument('--placement-yaw-deg',type=float,help='Fix red-side map placement heading when extending an earlier segment')
    p.add_argument('--route-members',nargs='+',help='Restrict matching to these preselected competition timber members')
    a=p.parse_args()
    if a.route_members and not a.mapped_faces:
        p.error('--route-members requires --mapped-faces')
    correction = RangeCalibration.load(a.range_calibration) if a.range_calibration else None
    if a.surveyed_only and not a.mapped_faces:
        p.error('--surveyed-only requires --mapped-faces')
    if a.individual_survey and not a.survey:
        p.error('Member survey options require --survey')
    saved_survey = None
    if a.saved_survey:
        saved_survey = json.loads(a.saved_survey.read_text()).get('survey')
        if not saved_survey:
            p.error('Input does not contain a survey')
    survey_error = None if a.survey_seed_error is None else [*a.survey_seed_error[:2],np.deg2rad(a.survey_seed_error[2])]
    if any(a.bay_offset) and not a.move_bay:
        p.error('--bay-offset requires --move-bay')
    error = [*a.seed_error[:2],np.deg2rad(a.seed_error[2])]
    print(json.dumps(evaluate(a.motion,a.output,a.side,a.begin,a.duration,a.noise_seed,a.outage,error,a.lane,a.mapped_faces,a.move_bay,a.bay_offset,a.survey,a.survey_noise_seed,survey_error,saved_survey,a.move_member,a.individual_survey,a.range_bias_mm/1000,a.surveyed_only,correction,a.route_members,a.placement_yaw_deg)))
