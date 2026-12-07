#!/usr/bin/env python3
"""Serve F405 and AMCL trajectories from a ROS graph on loopback."""
import argparse
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
from threading import Lock, Thread
import time

HISTORY_S = 180.
DISPLAY_PERIOD_S = .05
STOP_WINDOW_S = .5
MAX_AMCL_AGE_S = 30.


class Trajectories:
    def __init__(self, reference, map_id=None):
        origin = reference['course_from_odom']
        self.x, self.y, self.yaw = (float(origin[k]) for k in ('x_m', 'y_m', 'yaw_rad'))
        if not all(math.isfinite(v) for v in (self.x, self.y, self.yaw)):
            raise ValueError('course_from_odom must be finite')
        self.generation = tuple(reference['odom_generation'][k]
                                for k in ('boot', 'frame_epoch', 'config_revision'))
        self.map_id = map_id
        self.lock = Lock()
        self.stationary_since = None
        self.latest_amcl = None
        self.error = None
        self.tracks = {name: deque(maxlen=4000) for name in ('F405', 'AMCL')}
        self.last_seen = {name: None for name in self.tracks}
        self.last_stamp = {name: -math.inf for name in self.tracks}

    def append(self, name, message, odom=False, velocity_valid=False):
        stamp = message.header.stamp.sec + message.header.stamp.nanosec / 1e9
        position = message.pose.pose.position
        q = message.pose.pose.orientation
        if stamp <= 0 or not abs(math.hypot(q.x, q.y, q.z, q.w) - 1) < .01:
            return
        x, y = position.x, position.y
        yaw = math.atan2(2*(q.w*q.z + q.x*q.y), 1 - 2*(q.y*q.y + q.z*q.z))
        if odom:
            c, s = math.cos(self.yaw), math.sin(self.yaw)
            x, y = self.x + c*x - s*y, self.y + s*x + c*y
            yaw = math.remainder(yaw + self.yaw, math.tau)
        if not all(math.isfinite(v) for v in (stamp, x, y, yaw)):
            return
        now = time.monotonic()
        with self.lock:
            if self.error or stamp <= self.last_stamp[name]:
                return
            if name == 'AMCL' and (self.last_seen['F405'] is None or now - self.last_seen['F405'] > .5
                                   or abs(stamp - self.last_stamp['F405']) > .5):
                return
            if odom:
                twist = message.twist.twist
                if (velocity_valid and math.hypot(twist.linear.x, twist.linear.y) < .005
                        and abs(twist.angular.z) < math.radians(.5)):
                    if (self.stationary_since is None or now - self.last_seen[name] > .5
                            or stamp - self.last_stamp[name] > .5):
                        self.stationary_since = stamp
                else:
                    self.stationary_since = None
            else:
                self.latest_amcl = (x, y, yaw)
            self.last_stamp[name], self.last_seen[name] = stamp, now
            track = self.tracks[name]
            if not track or stamp - track[-1][0] >= DISPLAY_PERIOD_S:
                track.append((stamp, x, y, yaw))
            while track and track[0][0] < stamp - HISTORY_S:
                track.popleft()

    def odom(self, record):
        if (record.boot, record.frame_epoch, record.config_revision) != self.generation:
            with self.lock:
                self.error = 'F405の世代が変わりました。地図原点を再設定してください。'
                for track in self.tracks.values():
                    track.clear()
            return
        message = record.odometry
        if record.validity & 7 == 7 and message.header.frame_id == 'odom' and message.child_frame_id == 'base_link':
            self.append('F405', message, odom=True, velocity_valid=(record.validity & 0x38) == 0x38)
        else:
            with self.lock:
                self.stationary_since = None

    def amcl(self, message):
        if message.header.frame_id == 'course':
            self.append('AMCL', message)

    def snapshot(self):
        now = time.monotonic()
        with self.lock:
            stopped = (not self.error and self.stationary_since is not None
                       and now - self.last_seen['F405'] <= .5
                       and self.last_stamp['F405'] - self.stationary_since >= STOP_WINDOW_S)
            pose = None
            if (stopped and self.latest_amcl is not None
                    and self.stationary_since <= self.last_stamp['AMCL'] <= self.last_stamp['F405']
                    and now - self.last_seen['AMCL'] <= MAX_AMCL_AGE_S):
                pose = self.latest_amcl
            return {
                'error': self.error,
                'map_id': self.map_id,
                'origin_pose': pose,
                'tracks': [
                    {'label': name, 'points': list(track),
                     'age_s': None if self.last_seen[name] is None else round(now - self.last_seen[name], 3)}
                    for name, track in self.tracks.items()
                ],
            }


def serve(state, port):
    page = Path(__file__).with_name('trajectory_viewer.html').read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.split('?', 1)[0] == '/':
                body, content_type = page, 'text/html; charset=utf-8'
            elif self.path == '/state':
                body = json.dumps(state.snapshot(), allow_nan=False, separators=(',', ':')).encode()
                content_type = 'application/json'
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', content_type)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *_):
            pass

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', required=True, type=Path,
                        help='JSON containing course_from_odom and odom_generation')
    parser.add_argument('--map-id', help='Unique name for the active map and its coordinate frame')
    parser.add_argument('--port', type=int, default=8767)
    args = parser.parse_args()
    state = Trajectories(json.loads(args.reference.read_text()), args.map_id)

    import rclpy
    from geometry_msgs.msg import PoseWithCovarianceStamped
    from rclpy.executors import ExternalShutdownException
    from swerve_interfaces.msg import WheelOdometryState

    with serve(state, args.port) as server:
        rclpy.init(args=[])
        node = rclpy.create_node('swerve_trajectory_viewer')
        node.create_subscription(WheelOdometryState, '/odom/wheel_state', state.odom, 50)
        node.create_subscription(PoseWithCovarianceStamped, '/localization/amcl_pose', state.amcl, 10)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        print(f'http://127.0.0.1:{server.server_port}/?live=1', flush=True)
        try:
            rclpy.spin(node)
        except (KeyboardInterrupt, ExternalShutdownException):
            pass
        finally:
            server.shutdown()
            worker.join()
            node.destroy_node()
            rclpy.try_shutdown()


if __name__ == '__main__':
    main()
