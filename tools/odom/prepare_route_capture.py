"""Deskew a scan-pose capture for offline timber visibility analysis on a host clock."""
import argparse
import base64
import json
import sys
from pathlib import Path

import numpy as np
from motion_components import analyze_can
from range_calibration import RangeCalibration

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.localization.core import Localizer, Scan


def rotate(points, yaw):
    x,y = np.asarray(points).T
    return np.stack((np.cos(yaw)*x-np.sin(yaw)*y,np.sin(yaw)*x+np.cos(yaw)*y),axis=-1)


def calibrated_odometry(raw, rows, lead_ms, distance_gain):
    """Correct a relative F405 trajectory before interpolating individual beams."""
    if not np.isfinite([lead_ms, distance_gain]).all() or lead_ms < 0 or distance_gain <= 0:
        raise ValueError('Expected nonnegative yaw lead and positive odometry distance gain')
    if lead_ms == 0 and distance_gain == 1:
        return raw
    pose = raw.copy()
    pose[:, :2] *= distance_gain
    if lead_ms == 0:
        return pose
    rates = []
    for row in rows:
        value = row['value']
        rate = value.get('yaw_degps')
        if not value['validity'] & 0x20 or rate is None or not np.isfinite(rate):
            raise ValueError('Yaw lead requires valid F405 yaw rate in every pose')
        rates.append(rate)
    lead = lead_ms * .001 * np.deg2rad(np.asarray(rates) - rates[0])
    mid_lead = (lead[:-1] + lead[1:]) * .5
    translation = rotate(np.diff(pose[:, :2], axis=0), mid_lead)
    pose[:, 2] += lead
    mid_heading = (pose[:-1, 2] + pose[1:, 2]) * .5
    # The F405 has already subtracted yaw times the J4 forward offset (200 mm).
    lateral = -.200 * distance_gain * np.diff(lead)
    translation += rotate(np.column_stack((np.zeros_like(lateral), lateral)), mid_heading)
    pose[1:, :2] = pose[0, :2] + np.cumsum(translation, axis=0)
    return pose


def deskew(ranges, angles, poses, mount, *, return_endpoints=False):
    """Place each laser endpoint in the last beam's laser frame."""
    ok = np.isfinite(ranges)
    origins = poses[:,:2] + rotate(mount[:2],poses[:,2])
    bearing = poses[ok,2]+mount[2]+angles[ok]
    hits = origins[ok]+ranges[ok,None]*np.column_stack((np.cos(bearing),np.sin(bearing)))
    delta = hits-origins[-1]
    heading = np.arctan2(delta[:,1],delta[:,0])-poses[-1,2]-mount[2]
    # Pick the equivalent angle nearest the scan center for increasing or inverted grids.
    center = .5*(angles[-1]+angles[0])
    heading = center+(heading-center+np.pi)%(2*np.pi)-np.pi
    bins = np.rint((heading-angles[0])/(angles[1]-angles[0])).astype(int)
    valid = (bins>=0)&(bins<len(ranges))
    result = np.full(len(ranges),np.inf)
    indices = bins[valid]
    distances = np.linalg.norm(delta[valid],axis=1)
    np.minimum.at(result, indices, distances)
    if return_endpoints:
        # Preserve acquisition order for matchers that accept nonuniform bearings.
        source = np.flatnonzero(ok)[valid]
        endpoint_ranges = np.full_like(result, np.inf)
        endpoint_ranges[source] = distances
        bearings = np.array(angles, dtype=float, copy=True)
        bearings[source] = heading[valid]
        return result, endpoint_ranges, bearings
    return result


def prepare(folder, seed, mount, z_sign, lag_ms, ppm, range_max, bias, allow_short_losses=False, floor_ball=None,
            *, yaw_lead_ms=0., distance_gain=1., deskew_endpoints=False):
    from rclpy.serialization import deserialize_message
    from sensor_msgs.msg import LaserScan
    if floor_ball is not None:
        from tools.localization.ball_candidates import detect_balls, without_ball_returns
        if not np.isfinite(floor_ball).all() or min(floor_ball) <= 0:
            raise ValueError('Expected positive finite scan height and ball diameter')
    calibration = bias if isinstance(bias, RangeCalibration) else RangeCalibration(bias)
    ball_counts, removed_beams = [], []
    with (folder/'can/decoded.jsonl').open() as stream:
        rows=[r for line in stream if (r:=json.loads(line))['id']=='0x304']
    segments=analyze_can(rows, allow_short_losses=allow_short_losses)
    if len(segments)!=1 or segments[0]['samples']!=len(rows):
        raise ValueError('Need one continuous valid F405 trajectory')
    raw=np.array([[r['value']['x_mm']/1000,r['value']['y_mm']/1000,
                   np.deg2rad(r['value']['yaw_deg'])] for r in rows])
    raw[:,:2]=rotate(raw[:,:2]-raw[0,:2],-raw[0,2])
    raw[:,2]=np.unwrap(raw[:,2])-raw[0,2]
    raw=calibrated_odometry(raw,rows,yaw_lead_ms,distance_gain)
    us=np.array([r['capture_us'] for r in rows])
    missing = [(b['sequence']-a['sequence']) % 2**32 - 1 for a,b in zip(rows,rows[1:])]
    times=(us-us[0])*1e-6*(1+ppm*1e-6)
    origin=rows[0]['host_s']-lag_ms*.001
    scans,odom,ends=[],[],[]
    endpoint_ranges=[]
    beam_bearings=[]
    scan_ready=[]
    scan_range_max=[]
    history_segment=np.r_[0, np.cumsum(Localizer.odom_gap(times[:-1], times[1:]))]
    skipped_odom_gap=0
    first_geometry=None
    skipped=0
    with (folder/'scans.jsonl').open() as stream:
        for line in stream:
            row=json.loads(line)
            scan=deserialize_message(base64.b64decode(row['cdr_b64']),LaserScan)
            stamp=scan.header.stamp.sec*10**9+scan.header.stamp.nanosec
            if stamp!=row['header_ns']:
                raise ValueError('CDR and recorded first-beam timestamps disagree')
            start=(row['host_perf_ns']+row['host_after_clock_ns'])*.5e-9+(stamp-row['ros_now_ns'])*1e-9-origin
            r=np.asarray(scan.ranges,dtype=float)
            geometry=(scan.header.frame_id,len(r),scan.angle_min,scan.angle_increment)
            if not geometry[0] or len(r)<2 or not np.isfinite([*geometry[2:],scan.time_increment]).all() or geometry[3]==0 or scan.time_increment<0:
                raise ValueError('Invalid scan geometry')
            beam=start+np.arange(len(r))*scan.time_increment
            if beam[0]<times[0]-1e-9 or beam[-1]>times[-1]+1e-9:
                skipped+=1
                continue
            # Deskew requires every beam and both interpolation endpoints in one history.
            lower=max(0,np.searchsorted(times,beam[0]+1e-9,side='right')-1)
            upper=min(len(times)-1,np.searchsorted(times,beam[-1]-1e-9))
            if history_segment[lower] != history_segment[upper]:
                skipped_odom_gap+=1
                skipped+=1
                continue
            if first_geometry is not None and geometry!=first_geometry:
                raise ValueError('Scan geometry changed')
            first_geometry=geometry
            if ends and beam[-1]<=ends[-1]:
                raise ValueError('Non-increasing scan times')
            angles=z_sign*(geometry[2]+np.arange(len(r))*geometry[3])
            limit = min(range_max, scan.range_max)
            scan_range_max.append(float(calibration.apply(limit)))
            valid=(r>=scan.range_min)&(r<=limit)&np.isfinite(r)
            r=np.where(valid,calibration.apply(r),np.inf)
            r[r<=0]=np.inf
            if floor_ball is not None:
                observed = Scan(start, angles[0], angles[1]-angles[0], scan.time_increment,
                                scan.range_min, min(range_max,scan.range_max), r)
                balls = detect_balls(observed, *floor_ball)
                r = without_ball_returns(observed, balls).ranges
                ball_counts.append(len(balls))
                removed_beams.append(sum(b.last_beam-b.first_beam+1 for b in balls))
            poses=np.stack([np.interp(beam,times,col) for col in raw.T],axis=-1)
            if deskew_endpoints:
                corrected, distances, bearings = deskew(r, angles, poses, mount, return_endpoints=True)
                scans.append(corrected)
                endpoint_ranges.append(distances)
                beam_bearings.append(bearings)
            else:
                scans.append(deskew(r, angles, poses, mount))
            odom.append(poses[-1])
            ends.append(beam[-1])
            # Deskew needs the upper F405 interpolation bracket to have arrived.
            scan_ready.append(max(row['host_perf_ns']*1e-9,rows[upper]['host_s']))
    if not scans:
        raise ValueError('No scan fully covered by the mapped F405 clock')
    result = dict(ranges=scans,angles=angles,odom=odom,t=ends,seed=seed,laser=mount,
                enabled=np.ones(len(ends),bool),route_end_s=times[-1],frame=first_geometry[0],skipped=skipped,
                f405_yaw_lead_ms=yaw_lead_ms,f405_distance_gain=distance_gain,
                **calibration.metadata(),clock_rate_ppm=ppm,first_pose_receipt_lag_ms=lag_ms,
                lost_odom_frames=sum(missing),max_odom_interval_ms=float(np.diff(us).max()/1000),
                odom_series=raw,odom_host_capture=origin+times,
                odom_host_receipt=[r['host_s'] for r in rows],scan_host_ready=scan_ready, scan_range_max_m=scan_range_max)
    if deskew_endpoints:
        result['beam_bearings'] = beam_bearings
        result['endpoint_ranges'] = endpoint_ranges
    result['skipped_odom_gap'] = skipped_odom_gap
    # Older captures can contain pose only. Preserve missing/invalid velocities per frame.
    twists = np.full((len(rows), 3), np.nan)
    for i, row in enumerate(rows):
        v = row['value']
        values = [v.get(k) for k in ('vx_mps', 'vy_mps', 'yaw_degps')]
        if v['validity'] & 0x38 == 0x38 and all(x is not None and np.isfinite(x) for x in values):
            twists[i] = (distance_gain*values[0], distance_gain*values[1], np.deg2rad(values[2]))
    if np.isfinite(twists).any():
        result['odom_body_twist'] = twists
    if floor_ball is not None:
        result.update(floor_ball_geometry_m=floor_ball,ball_candidates=ball_counts,ball_beams_removed=removed_beams)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('capture',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--jig',nargs=3,type=float,required=True,metavar=('X_M','Y_M','YAW_DEG'))
    p.add_argument('--mount',nargs=3,type=float,required=True,metavar=('X_M','Y_M','YAW_DEG'))
    p.add_argument('--laser-z-sign',type=int,choices=(-1,1),required=True)
    p.add_argument('--first-pose-receipt-lag-ms',type=float,required=True)
    p.add_argument('--allow-short-odom-losses',action='store_true',
                   help='Allow up to 5 missing F405 frames over 60 ms in one generation; skip scans crossing gaps over 50 ms')
    p.add_argument('--f405-yaw-lead-ms',type=float,default=0.,help='Measured effective F405 heading lead in ms')
    p.add_argument('--f405-distance-gain',type=float,default=1.,help='Calibrated multiplier for F405 distances')
    p.add_argument('--clock-rate-ppm',type=float,default=0.)
    p.add_argument('--range-max',type=float,default=2.)
    p.add_argument('--deskew-endpoints', action='store_true',
                   help='Also save individual deskewed ranges and bearings in acquisition order')
    p.add_argument('--floor-ball',nargs=2,type=float,metavar=('SCAN_HEIGHT_M','DIAMETER_M'),
                   help='Mask floor-ball candidates in acquisition order before deskewing')
    p.add_argument('--range-calibration',type=Path)
    a=p.parse_args()
    bias=RangeCalibration.load(a.range_calibration) if a.range_calibration else RangeCalibration()
    if (not np.isfinite([*a.jig,*a.mount,a.first_pose_receipt_lag_ms,a.clock_rate_ppm,a.range_max]).all()
            or a.first_pose_receipt_lag_ms<0 or a.clock_rate_ppm<=-1e6 or a.range_max<=0):
        p.error('Invalid pose, clock or range parameters')
    def pose(v):
        return np.array([*v[:2],np.deg2rad(v[2])])
    data=prepare(a.capture,pose(a.jig),pose(a.mount),a.laser_z_sign,a.first_pose_receipt_lag_ms,a.clock_rate_ppm,a.range_max,bias,a.allow_short_odom_losses,a.floor_ball,
                 yaw_lead_ms=a.f405_yaw_lead_ms,distance_gain=a.f405_distance_gain, deskew_endpoints=a.deskew_endpoints)
    with a.output.open('xb') as f:
        np.savez_compressed(f,**data)
