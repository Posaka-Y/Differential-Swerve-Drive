"""Compare stopped F405 headings against two views of the same planar wall."""
import argparse
import base64
import json
from pathlib import Path

import numpy as np

from motion_components import analyze_can


def wall_normal(scan, sector):
    angles = scan.angle_min + np.arange(len(scan.ranges))*scan.angle_increment
    ranges = np.asarray(scan.ranges)
    keep = ((angles >= np.deg2rad(sector[0])) & (angles <= np.deg2rad(sector[1])) &
            np.isfinite(ranges) & (ranges >= scan.range_min) & (ranges <= scan.range_max))
    points = (ranges[keep] * np.array([np.cos(angles[keep]), np.sin(angles[keep])])).T
    if len(points) < 12:
        return None
    # Seed the line with well-separated ray pairs so a short foreground return
    # cannot tilt the initial least-squares fit away from the wall.
    selected = points[np.linspace(0, len(points)-1, 12, dtype=int)]
    first, last = np.triu_indices(len(selected), k=3)
    delta = selected[last]-selected[first]
    lengths = np.linalg.norm(delta, axis=1)
    valid = lengths >= .3
    if not valid.any():
        return None
    delta = delta[valid]/lengths[valid, None]
    normals = np.column_stack((-delta[:,1], delta[:,0]))
    distances = points @ normals.T - np.sum(selected[first[valid]]*normals, axis=1)
    inliers = np.abs(distances) <= .015
    accepted = points[inliers[:, np.argmax(inliers.sum(axis=0))]]
    if len(accepted) < max(12, .75*len(points)):
        return None
    for _ in range(3):
        center = accepted.mean(axis=0)
        _, axes = np.linalg.eigh(np.cov((accepted-center).T))
        normal = axes[:, 0]
        residual = (points-center) @ normal
        accepted = points[np.abs(residual-np.median(residual)) <= .015]
        if len(accepted) < max(12, .75*len(points)):
            return None
    center = accepted.mean(axis=0)
    _, axes = np.linalg.eigh(np.cov((accepted-center).T))
    normal, tangent = axes.T
    if np.ptp(accepted @ tangent) < .5 or np.sqrt(np.mean(((accepted-center) @ normal)**2)) > .008:
        return None
    normal = normal * np.sign(center @ normal)
    return np.arctan2(normal[1], normal[0])


def circular_center(values):
    angles = np.asarray(values)
    residual = np.angle(np.exp(1j*(angles-angles[0])))
    return angles[0] + np.median(residual), np.rad2deg(np.ptp(residual))


def compare(folder, windows, sectors, z_sign):
    from rclpy.serialization import deserialize_message
    from sensor_msgs.msg import LaserScan
    with (folder/'can/decoded.jsonl').open() as stream:
        poses = [r for line in stream if (r := json.loads(line))['id']=='0x304']
    if not poses:
        raise ValueError('No decoded F405 poses')
    origin = poses[0]['host_s']
    intervals = np.asarray(windows) + origin
    if not np.all(np.isfinite(intervals)) or not np.all(np.diff(intervals.ravel()) > 0):
        raise ValueError('Expected ordered, disjoint stop windows')
    start, end = intervals[0,0], intervals[-1,1]
    if start < origin or end > poses[-1]['host_s']:
        raise ValueError('Stop windows extend beyond pose recording')
    records = [r for r in poses if start <= r['host_s'] <= end]
    segments = analyze_can(records)
    if len(segments) != 1 or segments[0]['samples'] != len(records):
        raise ValueError('Discontinuous F405 trajectory between stops')
    normals = [[], []]
    frames = set()
    with (folder/'scans.jsonl').open() as stream:
        for line in stream:
            r = json.loads(line)
            for i, (lo, hi) in enumerate(intervals):
                if lo <= r['host_perf_ns']*1e-9 <= hi:
                    scan = deserialize_message(base64.b64decode(r['cdr_b64']), LaserScan)
                    frames.add(scan.header.frame_id)
                    a = wall_normal(scan, sectors[i])
                    if a is not None:
                        normals[i].append(a)
    if len(frames) != 1:
        raise ValueError('Expected one LiDAR frame throughout both stops')
    holds = []
    for (lo,hi), angles in zip(intervals, normals):
        samples = [r['value'] for r in records if lo <= r['host_s'] <= hi]
        if len(samples) < 5 or len(angles) < 5:
            raise ValueError('Need at least five usable scans and poses per stop')
        xy = np.array([[v['x_mm'],v['y_mm']] for v in samples])
        yaw, yaw_span = circular_center(np.deg2rad([v['yaw_deg'] for v in samples]))
        wall, wall_span = circular_center(angles)
        if np.linalg.norm(np.ptp(xy,axis=0)) > 3 or yaw_span > .2 or wall_span > .5:
            raise ValueError('Window contains motion or inconsistent wall measurements')
        holds.append(dict(wall_deg=float(np.rad2deg(wall)), f405_deg=float(np.rad2deg(yaw)),
                          wall_span_deg=float(wall_span), scans=len(angles), poses=len(samples)))
    def wrap(deg):
        return (deg+180)%360-180
    wall = wrap(-z_sign*(holds[1]['wall_deg']-holds[0]['wall_deg']))
    f405 = wrap(holds[1]['f405_deg']-holds[0]['f405_deg'])
    return dict(wall_turn_deg=wall, f405_turn_deg=f405, error_deg=wrap(f405-wall), holds=holds)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('capture', type=Path)
    for key in ('before','after'):
        p.add_argument('--'+key,type=float,nargs=2,required=True,metavar=('START_S','END_S'))
        p.add_argument('--'+key+'-sector',type=float,nargs=2,required=True,metavar=('MIN_DEG','MAX_DEG'))
    p.add_argument('--laser-z-sign',type=int,choices=(-1,1),required=True,help='Sign of scan-frame Z along chassis up')
    args = p.parse_args()
    try:
        result = compare(args.capture,[args.before,args.after],[args.before_sector,args.after_sector],args.laser_z_sign)
    except ValueError as exc:
        p.error(str(exc))
    print(json.dumps(result,indent=2,allow_nan=False))
