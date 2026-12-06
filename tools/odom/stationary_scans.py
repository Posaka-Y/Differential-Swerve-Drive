"""Extract a stationary window of planar LaserScan returns from a scan-pose capture."""
import argparse
import base64
import json
from pathlib import Path

import numpy as np
from motion_components import analyze_can


def extract(folder, window, z_sign):
    from rclpy.serialization import deserialize_message
    from sensor_msgs.msg import LaserScan

    with (folder/'can/decoded.jsonl').open() as stream:
        poses = [row for line in stream if (row := json.loads(line))['id']=='0x304']
    if not poses or not np.isfinite(window).all() or not 0 <= window[0] < window[1]:
        raise ValueError('Expected a valid stop window and F405 poses')
    lo, hi = np.asarray(window) + poses[0]['host_s']
    poses = [p for p in poses if lo <= p['host_s'] <= hi]
    segments = analyze_can(poses)
    if len(poses)<5 or len(segments)!=1 or segments[0]['samples']!=len(poses):
        raise ValueError('Insufficient continuous F405 poses')
    values = [p['value'] for p in poses]
    xy = np.array([[v['x_mm'],v['y_mm']] for v in values])
    yaw = np.unwrap(np.deg2rad([v['yaw_deg'] for v in values]))
    if np.linalg.norm(np.ptp(xy,axis=0))>3 or np.rad2deg(np.ptp(yaw))>.2:
        raise ValueError('F405 moved during the selected window')
    geometry = None
    samples = []
    stamps = set()
    with (folder/'scans.jsonl').open() as stream:
        for line in stream:
            row = json.loads(line)
            if not poses[0]['host_s'] <= row['host_perf_ns']*1e-9 <= poses[-1]['host_s']:
                continue
            scan = deserialize_message(base64.b64decode(row['cdr_b64']),LaserScan)
            key = (scan.header.frame_id,len(scan.ranges),scan.angle_min,scan.angle_increment)
            if not key[0] or key[1]<12 or not np.isfinite(key[2:]).all() or key[3]==0:
                raise ValueError('Invalid scan geometry')
            if geometry is not None and key != geometry:
                raise ValueError('Laser frame or beam geometry changed')
            geometry = key
            stamp = (scan.header.stamp.sec,scan.header.stamp.nanosec)
            if stamp in stamps:
                continue
            stamps.add(stamp)
            r = np.asarray(scan.ranges,dtype=float)
            samples.append(np.where(np.isfinite(r)&(r>=scan.range_min)&(r<=scan.range_max)&(r>0),r,np.inf))
    if len(samples)<5:
        raise ValueError('Need five distinct scans between stationary pose receipts')
    frame,count,start,increment = geometry
    return dict(frame=frame,angles=z_sign*(start+np.arange(count)*increment),ranges=np.stack(samples))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--window',nargs=2,type=float,required=True,metavar=('START_S','END_S'))
    parser.add_argument('--laser-z-sign',type=int,choices=(-1,1),required=True)
    args=parser.parse_args()
    try:
        data=extract(args.capture,args.window,args.laser_z_sign)
    except ValueError as exc:
        parser.error(str(exc))
    with args.output.open('xb') as stream:
        np.savez_compressed(stream,**data)
