#!/usr/bin/env python3
"""Record /scan with per-scan wall fits for distance / parallelism evaluation.

Run inside the ROS 2 env (urg_node2 publishes /scan):
    .local/ros2/run python tools/linux/lidar_wall_capture.py --output <run>/lidar.jsonl [--wall-bearing 40]
    .local/ros2/run python tools/linux/lidar_wall_capture.py --survey      # list wall candidates and exit

Receive-only. Each line: {"t": host monotonic (same clock as canable_rc.py),
"stamp": ROS header time, "walls": tracked fits, "ranges_mm": int16 base64}.
Raw ranges are kept so walls can be re-extracted offline with other settings.
See lidar_walls.py for the geometry (normal angle / perpendicular distance).
"""
import argparse
import base64
import json
import math
import signal
import sys
import time
from pathlib import Path

import socket

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from lidar_mount import level_scan
import lidar_walls as lw  # noqa: E402


def encode_ranges(ranges):
    r = np.asarray(ranges, dtype=float)
    mm = np.where(np.isfinite(r), np.clip(np.round(r * 1000), 0, 32767), -1).astype('<i2')
    return base64.b64encode(mm.tobytes()).decode('ascii')


def decode_ranges(text):
    mm = np.frombuffer(base64.b64decode(text), dtype='<i2').astype(float)
    return np.where(mm < 0, np.nan, mm / 1000.0)


VIEW_HALF_ANGLE_DEG = 95.0
CORRIDOR_EDGE_BAND_M = 0.025


def visible_ranges(angle_min, angle_increment, ranges, mount_yaw_deg, range_min, range_max):
    """Keep valid returns within the forward 190° in body coordinates."""
    r = np.asarray(ranges, dtype=float)
    beam = angle_min + angle_increment * np.arange(len(r)) + math.radians(mount_yaw_deg)
    bearing = np.arctan2(np.sin(beam), np.cos(beam))
    in_view = np.abs(bearing) <= math.radians(VIEW_HALF_ANGLE_DEG) + 1e-7
    return np.where(in_view & (r >= range_min) & (r <= range_max), r, np.inf)


def path_clearance(angle_min, angle_increment, ranges, half_width_m, mount_yaw_deg=0.0, direction=1):
    """Nearest return inside the travel corridor (body +X if direction>0, -X otherwise), measured
    along the travel axis from the laser. Laser frame is rotated by mount_yaw_deg from the body.
    Returns (distance_m or None if the corridor is empty, number of corridor returns)."""
    r = np.asarray(ranges, dtype=float)
    a = angle_min + angle_increment * np.arange(len(r)) + np.radians(mount_yaw_deg)
    ok = np.isfinite(r)
    x, y = r[ok] * np.cos(a[ok]) * direction, r[ok] * np.sin(a[ok])
    m = (x > 0) & (np.abs(y) <= half_width_m)
    return (float(x[m].min()) if m.any() else None), int(m.sum())


def choose_seed(walls, bearing=None, count=2):
    tracker = lw.WallTracker()
    if bearing is not None:
        walls = sorted(walls, key=lambda w: abs(lw._wrap(w['bearing_deg'] - bearing)))
        tracker.tracks.append(dict(name='wall0', normal_deg=walls[0]['normal_deg'], d_m=walls[0]['d_m'],
                                   seed_bearing_deg=walls[0]['bearing_deg'], seed_length_m=walls[0]['length_m']))
        rest = [w for w in walls[1:]]
        rest.sort(key=lambda w: -w['length_m'])
        for w in rest:
            if len(tracker.tracks) >= count:
                break
            if all(abs(lw._wrap(w['normal_deg'] - t['normal_deg'])) >= 30 for t in tracker.tracks):
                tracker.tracks.append(dict(name=f'wall{len(tracker.tracks)}', normal_deg=w['normal_deg'], d_m=w['d_m'],
                                           seed_bearing_deg=w['bearing_deg'], seed_length_m=w['length_m']))
    else:
        tracker.seed(walls, count)
    return tracker


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--upright', action='store_true', help='use a physically upright laser or pre-leveled input')
    p.add_argument('--topic', default='/scan')
    p.add_argument('--output', help='JSONL, never overwritten')
    p.add_argument('--survey', action='store_true', help='print wall candidates from a few scans and exit')
    p.add_argument('--wall-bearing', type=float, help='seed wall0 as the candidate nearest this bearing (deg, laser frame)')
    p.add_argument('--right-wall-distance', type=float,
                   help='Seed wall0 on the right at this measured LiDAR distance in metres')
    p.add_argument('--right-wall-normal-deg', type=float, default=-90.0,
                   help='Seed normal of the right wall in the body frame (default -90 = parallel); measure it when the body is turned')
    p.add_argument('--measure-right-wall-at-start', action='store_true',
                   help='fit the right wall near the survey hint before announcing readiness')
    p.add_argument('--wall-band-m', type=float, default=0.03, help='refit band around the tracked line (m)')
    p.add_argument('--wall-max-rms-m', type=float, default=0.012, help='reject a wall fit above this rms (m); raise for an uneven wall')
    p.add_argument('--wall-min-points', type=int, default=40)
    p.add_argument('--walls', type=int, default=2, help='number of tracked walls (distinct directions)')
    p.add_argument('--max-range', type=float, default=lw.MAX_RANGE_M)
    p.add_argument('--seconds', type=float, default=0)
    p.add_argument('--guard-udp', type=int, help='send per-scan guard data to 127.0.0.1:<port> (canable_rc.py --auto-plan)')
    p.add_argument('--mount-yaw-deg', type=float, default=0.0, help='laser +x relative to body +X (CCW), for the corridor')
    p.add_argument('--corridor-half-width', type=float, default=0.35, help='half width of the travel corridor (m)')
    a = p.parse_args(argv)
    if not a.survey and not a.output:
        p.error('--output or --survey required')

    if a.right_wall_distance is not None and not 0.3 <= a.right_wall_distance <= a.max_range:
        p.error('--right-wall-distance must be within [0.3, --max-range]')

    if a.measure_right_wall_at_start and a.right_wall_distance is None:
        p.error('--measure-right-wall-at-start requires --right-wall-distance')

    import rclpy
    from rclpy.qos import qos_profile_sensor_data
    from rclpy.signals import SignalHandlerOptions
    from sensor_msgs.msg import LaserScan

    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    node = rclpy.create_node('swerve_lidar_wall_capture')
    queue = []
    node.create_subscription(LaserScan, a.topic, lambda m: queue.append((time.monotonic(), m)), qos_profile_sensor_data)
    stop = {'v': False}
    signal.signal(signal.SIGTERM, lambda *_: stop.update(v=True))
    signal.signal(signal.SIGINT, lambda *_: stop.update(v=True))
    out = None
    tracker = None
    acquisition = None
    if a.measure_right_wall_at_start:
        acquisition = lw.RightWallStart(a.right_wall_normal_deg - a.mount_yaw_deg, a.right_wall_distance)
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if a.guard_udp else None
    n = 0
    started = time.monotonic()
    try:
        if a.output:
            Path(a.output).parent.mkdir(parents=True, exist_ok=True)
            out = open(a.output, 'x')
        while not stop['v'] and (not a.seconds or time.monotonic() - started < a.seconds):
            rclpy.spin_once(node, timeout_sec=0.1)
            while queue:
                t, m = queue.pop(0)
                angle_min, level_ranges = level_scan(m.angle_min, m.angle_increment, m.ranges, not a.upright)
                ranges = visible_ranges(angle_min, m.angle_increment, level_ranges, a.mount_yaw_deg,
                                        m.range_min, m.range_max)
                pts, ang = lw.points(angle_min, m.angle_increment, ranges, a.max_range)
                walls = lw.extract(pts, ang)
                if a.survey:
                    n += 1
                    if n >= 10:
                        fwd = path_clearance(angle_min, m.angle_increment, ranges, a.corridor_half_width, a.mount_yaw_deg, 1)
                        print(json.dumps(dict(frame=m.header.frame_id, scans=n, forward_clear_m=fwd[0], forward_returns=fwd[1], candidates=[
                            {k: round(v, 3) if isinstance(v, float) else v for k, v in w.items()} for w in walls]), indent=1))
                        return 0
                    continue
                if tracker is None:
                    if a.right_wall_distance is None:
                        if not walls:
                            continue
                        tracker = choose_seed(walls, a.wall_bearing, a.walls)
                    else:
                        if acquisition is None:
                            seed = dict(name='wall0', normal_deg=a.right_wall_normal_deg - a.mount_yaw_deg,
                                        d_m=a.right_wall_distance)
                        else:
                            seed = acquisition.update(pts, band_m=a.wall_band_m, min_points=a.wall_min_points,
                                                      max_rms_m=a.wall_max_rms_m)
                            if seed is None:
                                continue
                        tracker = lw.WallTracker()
                        tracker.tracks.append(seed)
                    meta = dict(event='lidar_start', t=t, topic=a.topic, frame=m.header.frame_id,
                                mount_inverted=not a.upright, ranges_frame='level_laser', raw_angle_min=m.angle_min,
                                angle_min=angle_min, angle_increment=m.angle_increment, n_ranges=len(m.ranges),
                                range_min=m.range_min, range_max=m.range_max, max_range_used=a.max_range,
                                view_half_angle_deg=VIEW_HALF_ANGLE_DEG, mount_yaw_deg=a.mount_yaw_deg,
                                seeds=tracker.tracks, candidates=walls[:6])
                    out.write(json.dumps(meta) + '\n')
                    seeds = [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in s.items()}
                             for s in tracker.tracks]
                    print(json.dumps(dict(event='lidar_start', seeds=seeds)), flush=True)
                fits = tracker.refit(pts, band_m=a.wall_band_m, min_points=a.wall_min_points, max_rms_m=a.wall_max_rms_m)
                fwd = path_clearance(angle_min, m.angle_increment, ranges, a.corridor_half_width, a.mount_yaw_deg, 1)
                if udp:
                    right_clear, _ = path_clearance(
                        angle_min, m.angle_increment, ranges, a.corridor_half_width, a.mount_yaw_deg + 90, 1)
                    inner_clear, _ = path_clearance(
                        angle_min, m.angle_increment, ranges, max(0.0, a.corridor_half_width - CORRIDOR_EDGE_BAND_M),
                        a.mount_yaw_deg, 1)
                    w0 = fits.get('wall0')
                    guard = dict(t=t, forward_clear_m=fwd[0], forward_returns=fwd[1], forward_inner_clear_m=inner_clear, right_clear_m=right_clear,
                                 wall0_d_m=None if w0 is None else w0['d_m'],
                                 wall0_normal_deg=None if w0 is None else w0['normal_deg'])
                    if a.right_wall_distance is not None:
                        left_clear, _ = path_clearance(angle_min, m.angle_increment, ranges,
                                                       a.corridor_half_width, a.mount_yaw_deg - 90, 1)
                        visible = ranges[np.isfinite(ranges)]
                        guard.update(left_clear_m=left_clear,
                                     rotation_clear_m=float(visible.min()) if len(visible) else None,
                                     right_wall_normal_deg=None if w0 is None else w0['normal_deg'] + a.mount_yaw_deg)
                    udp.sendto(json.dumps(guard).encode(), ('127.0.0.1', a.guard_udp))
                stamp = m.header.stamp.sec + m.header.stamp.nanosec * 1e-9
                out.write(json.dumps(dict(t=t, stamp=stamp, walls={k: (None if v is None else {
                    'normal_deg': round(v['normal_deg'], 4), 'd_m': round(v['d_m'], 5), 'rms_m': round(v['rms_m'], 5),
                    'n': v['n'], 'length_m': round(v['length_m'], 3), 's_min_m': round(v['s_min_m'], 4),
                    's_max_m': round(v['s_max_m'], 4)}) for k, v in fits.items()},
                    forward_clear_m=None if fwd[0] is None else round(fwd[0], 4),
                    ranges_mm=encode_ranges(level_ranges))) + '\n')
                n += 1
                if n % 40 == 0:
                    print(json.dumps(dict(scans=n, walls={k: (None if v is None else (round(v['d_m'], 4), round(v['normal_deg'], 2)))
                                                          for k, v in fits.items()})), flush=True)
    finally:
        if out:
            out.write(json.dumps(dict(event='lidar_stop', t=time.monotonic(), scans=n)) + '\n')
            out.close()
        node.destroy_node()
        rclpy.try_shutdown()
    return 0


if __name__ == '__main__':
    sys.exit(main())
