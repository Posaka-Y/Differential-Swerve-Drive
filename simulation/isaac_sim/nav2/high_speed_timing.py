"""Synthetic rolling-scan timing trial in an 8 x 4 m rectangular room."""
import argparse
import json
from pathlib import Path

import numpy as np

ANGLES = np.linspace(np.pi/2, -np.pi/2, 721)
MOUNT = .275
DT = .01
TIMES = np.arange(321)*DT
START = np.array([1., 1.65, 0.])


def trajectory(t):
    u = np.clip((t-.2)/2.4, 0, 1)
    x = 4.273*1.2*(u-np.sin(2*np.pi*u)/(2*np.pi))
    yaw = .24*np.sin(2*np.pi*u)**3
    return np.stack((x, 0*x, yaw), axis=-1)


def odometry(t, scale_error_pct=.3, distance_gain=1.):
    # Synthetic scale and heading errors, sampled at 100 Hz.
    sampled = trajectory(TIMES)
    sampled[:, 0] *= 1. + scale_error_pct/100
    sampled[:, 2] += .001*sampled[:, 0]
    sampled[:, :2] *= distance_gain
    return np.stack([np.interp(t, TIMES, v) for v in sampled.T], axis=-1)


def sensor(pose):
    yaw = pose[..., 2]
    return pose[..., :2] + MOUNT*np.stack((np.cos(yaw), np.sin(yaw)), axis=-1)


def wall_scan(truth, noise, room_length, room_width=4., range_max=6., segments=(), circles=()):
    origin = sensor(truth)
    angle = truth[:, 2]+ANGLES
    dx, dy = np.cos(angle), np.sin(angle)
    with np.errstate(divide='ignore'):
        wall_x = (np.where(dx > 0, room_length, 0.)-origin[:, 0])/dx
        wall_y = (np.where(dy > 0, room_width, 0.)-origin[:, 1])/dy
    wall_x[abs(dx) < 1e-12] = np.inf
    wall_y[abs(dy) < 1e-12] = np.inf
    distance = np.minimum(wall_x, wall_y)
    for x0, y0, x1, y1 in segments:
        sx, sy = x1-x0, y1-y0
        denom = dx*sy-dy*sx
        ox, oy = x0-origin[:, 0], y0-origin[:, 1]
        with np.errstate(divide='ignore', invalid='ignore'):
            along = (ox*sy-oy*sx)/denom
            fraction = (ox*dy-oy*dx)/denom
        hit = (abs(denom) > 1e-12) & (fraction >= 0) & (fraction <= 1) & (along >= 0)
        distance = np.minimum(distance, np.where(hit, along, np.inf))
    for x, y, radius in circles:
        ox, oy = x-origin[:, 0], y-origin[:, 1]
        forward = ox*dx+oy*dy
        chord_sq = radius**2-(ox*dy-oy*dx)**2
        near = forward-np.sqrt(np.maximum(chord_sq, 0.))
        distance = np.minimum(distance, np.where((chord_sq >= 0) & (near > 0), near, np.inf))
    r = distance + noise
    valid = (r >= .1) & (r <= range_max)
    return r, valid


def generate(path, offset_ms, scan_hz=10, room_length=8., noise_seed=405, scale_error_pct=.3, distance_gain=1., range_max=6.):
    ends = .1 + np.arange(3*scan_hz+1)/scan_hz
    # Positive offset pairs a scan with odometry later than its actual acquisition.
    shift = offset_ms/1000
    write_scans(path, ends, shift, noise_seed, room_length, START,
                lambda t: trajectory(t)+START, lambda t: odometry(t, scale_error_pct, distance_gain),
                dict(distance_gain=distance_gain, scale_error_pct=scale_error_pct), range_max=range_max)


def write_scans(path, ends, shift, noise_seed, room_length, seed, world_pose, odom_pose, metadata, room_width=4., range_max=6., segments=(), circles=(), scan_filter=None, map_segments=None, range_bias_m=0., range_correction_m=0., range_calibration=None):
    if not .1 < range_max <= 6.:
        raise ValueError("Range cap must be above 0.1 and at most 6 m")
    rng = np.random.default_rng(noise_seed)
    raw, corrected, instant = [], [], []
    for end in ends:
        t = end + np.linspace(-.0125, 0., len(ANGLES))
        noise = rng.normal(range_bias_m, .012, len(t))
        r, valid = wall_scan(world_pose(t), noise, room_length, room_width, range_max, segments, circles)
        ideal, hits = wall_scan(world_pose(np.full_like(t, end)), noise, room_length, room_width, range_max, segments, circles)
        if range_calibration is None:
            r -= range_correction_m
            ideal -= range_correction_m
        else:
            r = range_calibration.apply(r)
            ideal = range_calibration.apply(ideal)
        valid &= (r >= .1) & (r <= range_max)
        hits &= (ideal >= .1) & (ideal <= range_max)
        instant.append(np.where(hits, ideal, np.inf))
        raw.append(np.where(valid, r, np.inf))
        if scan_filter is not None:
            valid &= scan_filter(raw[-1], end)
        p = odom_pose(t+shift)[valid]
        end_pose = odom_pose(end+shift)
        a = p[:, 2]+ANGLES[valid]
        v = sensor(p)-sensor(end_pose) + r[valid,None]*np.column_stack((np.cos(a),np.sin(a)))
        bearing = np.arctan2(v[:,1],v[:,0])-end_pose[2]
        bins = np.rint((bearing-ANGLES[0])/(ANGLES[1]-ANGLES[0])).astype(int)
        inside = (bins >= 0) & (bins < len(ANGLES))
        scan = np.full(len(ANGLES),np.inf)
        np.minimum.at(scan,bins[inside],np.linalg.norm(v[inside],axis=1))
        scan[scan > range_max] = np.inf
        corrected.append(scan)
    grid = np.zeros((round(room_width/.005),round(room_length/.005)),dtype=np.int8)
    grid[[0,-1],:] = grid[:,[0,-1]] = 100
    for x0, y0, x1, y1 in (segments if map_segments is None else map_segments):
        length = np.hypot(x1-x0, y1-y0)
        x, y = np.linspace((x0, y0), (x1, y1), int(np.ceil(length/.0025))+1).T
        # A segment on the positive room boundary belongs to the last cell.
        cols = np.clip(np.floor(x/.005).astype(int), 0, grid.shape[1]-1)
        rows = np.clip(np.floor(y/.005).astype(int), 0, grid.shape[0]-1)
        grid[rows, cols] = 100
    for mode, ranges in [('raw',raw),('deskew',corrected),('instant',instant)]:
        np.savez_compressed(path/f'{mode}.npz', grid=grid, origin=[0.,0.], resolution=.005,
                            **metadata, range_max=range_max, seed=seed, laser=[MOUNT,0.,0.], t=ends, ranges=ranges,
                            truth=world_pose(ends), raw=odom_pose(ends+shift)+seed,
                            odom=odom_pose(ends+shift), enabled=np.ones(len(ends),bool))


def evaluate(path, offset_ms, modes=('raw','deskew','instant')):
    with np.load(path/'deskew.npz') as data:
        scale_error_pct = float(data.get('scale_error_pct', .3))
        distance_gain = float(data.get('distance_gain', 1.))
    for mode in modes:
        replay = json.loads((path/f'{mode}.json').read_text())
        source = np.asarray(replay['amcl'])
        # Corrections arrive 50 ms after last beam. Score both methods on identical ticks.
        ticks = np.arange(15, 311)
        t = TIMES[ticks]
        ends = np.asarray(replay["t"])
        j = np.searchsorted(np.rint(ends*1000).astype(int)+50, ticks*10, side="right")-1
        anchor = odometry(ends[j]+offset_ms/1000, scale_error_pct, distance_gain)
        yaw = source[j,2]-anchor[:,2]
        for age in [0, 10, 20]:
            age_ticks = age//10
            last = odometry(TIMES[ticks-age_ticks], scale_error_pct, distance_gain)
            velocity = (last-odometry(TIMES[ticks-age_ticks-1], scale_error_pct, distance_gain))/DT
            for predict in ([False, True] if age else [False]):
                now = last + velocity*(age/1000) if predict else last
                dx,dy = (now[:,:2]-anchor[:,:2]).T
                xy = source[j,:2]+np.column_stack((np.cos(yaw)*dx-np.sin(yaw)*dy,
                                                    np.sin(yaw)*dx+np.cos(yaw)*dy))
                delta_mm = (xy-(trajectory(t)+START)[:,:2])*1000
                error = np.linalg.norm(delta_mm,axis=1)
                print(mode, offset_ms, age, predict, round(error.max(),1),
                      round(np.sqrt(np.mean(error**2)),1), round(.01*np.count_nonzero(error[:-1]>20),2),
                      *np.round(np.max(abs(delta_mm),axis=0),1))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['generate','evaluate'])
    parser.add_argument('directory', type=Path)
    parser.add_argument('--clock-ms', type=float, default=0.)
    parser.add_argument('--scan-hz', type=int, choices=[10,20,40], default=10)
    parser.add_argument('--room-length', type=int, choices=[7,8,14], default=8,
                        help="7 m exposes the front wall from the start; 14 m keeps it beyond 6 m")
    parser.add_argument('--result', nargs='+', default=['raw','deskew','instant'],
                        help="Replay result JSON stems to evaluate")
    parser.add_argument('--noise-seed', type=int, default=405)
    parser.add_argument('--scale-error-pct', type=float, default=.3)
    parser.add_argument('--distance-gain', type=float, default=1.)
    parser.add_argument('--range-max', type=float, default=6.)
    args = parser.parse_args()
    if not np.isfinite(args.distance_gain) or args.distance_gain <= 0:
        parser.error('--distance-gain must be finite and positive')
    args.directory.mkdir(parents=True, exist_ok=True)
    if args.action == 'generate':
        generate(args.directory, args.clock_ms, args.scan_hz, args.room_length, args.noise_seed, args.scale_error_pct, args.distance_gain, args.range_max)
    else:
        evaluate(args.directory, args.clock_ms, args.result)
