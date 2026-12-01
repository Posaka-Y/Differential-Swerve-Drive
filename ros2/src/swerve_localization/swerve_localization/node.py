"""ROS 2 adapter. Delays publication to reorder capture-stamped inputs."""
import hashlib
import heapq
import math
from pathlib import Path

import numpy as np
import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped, TransformStamped
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import LaserScan
from swerve_interfaces.msg import LocalizationStatus, WheelOdometryState
from swerve_interfaces.srv import Mark, SetOrigin
from tf2_ros import Buffer, TransformBroadcaster, TransformException, TransformListener

from . import wall_extract
from .core import CourseFilter, OdomSample, load_course, rotation, wrap


def seconds(stamp):
    return stamp.sec + stamp.nanosec * 1e-9


def quaternion_yaw(angle):
    return math.sin(angle / 2), math.cos(angle / 2)


def odom_pose(message):
    p = message.pose.pose.position
    q = message.pose.pose.orientation
    return p.x, p.y, yaw_from_quaternion(q)


def yaw_from_quaternion(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y*q.y + q.z*q.z))


class Localizer(Node):
    def __init__(self):
        super().__init__('course_localizer')
        course = Path(self.declare_parameter('course_file', '').value)
        self.mode = self.declare_parameter('odom_input', 'metadata').value
        require_meta = self.declare_parameter('require_odom_meta', True).value
        laser = self.declare_parameter('laser_extrinsics', [float('nan')] * 3).value
        from_tf = self.declare_parameter('laser_extrinsics_from_tf', False).value
        self.laser_frame = self.declare_parameter('laser_frame', 'laser').value
        self.lag = self.declare_parameter('reorder_s', .12).value
        if self.mode not in ('metadata', 'odometry') or (require_meta and self.mode != 'metadata'):
            raise ValueError('pose-only ODOM requires require_odom_meta:=false')
        if not .06 <= self.lag <= .5:
            raise ValueError('reorder_s must be within 0.06–0.5 s')
        self.walls = load_course(course)
        self.core = None if from_tf else CourseFilter(self.walls, laser)
        self.scan_inverted = False
        self.tf_buffer = Buffer(node=self) if from_tf else None
        self.tf_listener = TransformListener(self.tf_buffer, self) if from_tf else None
        self.course_hash = hashlib.sha256(course.read_bytes()).hexdigest()
        self.queue = []
        self.order = self.late = 0
        self.last_tick = self.processed = -math.inf
        self.latest = self.last_stamp = None
        self.stationary_since = None
        self.scans = []
        self.pose_pub = self.create_publisher(PoseWithCovarianceStamped, '/localization/pose', 10)
        self.status_pub = self.create_publisher(LocalizationStatus, '/localization/status', 10)
        self.tf = TransformBroadcaster(self) if self.declare_parameter('publish_tf', False).value else None
        if self.mode == 'metadata':
            self.create_subscription(WheelOdometryState, '/odom/wheel_state', self.metadata, 50)
        else:
            self.create_subscription(Odometry, '/odom/wheel', lambda message: self.odometry(message), qos_profile_sensor_data)
        self.create_subscription(LaserScan, '/scan', self.scan, qos_profile_sensor_data)
        self.create_service(SetOrigin, '~/set_origin', self.set_origin)
        self.create_service(SetOrigin, '~/set_laser_origin', self.set_laser_origin)
        self.create_service(Mark, '~/mark', self.mark)
        self.create_timer(.02, self.tick)

    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def enqueue(self, stamp, kind, payload):
        now = self.now()
        if stamp <= self.processed or stamp > now + .05 or len(self.queue) >= 512:
            self.late += 1
            if kind == 0:
                self.core.invalidate()
            return
        self.order += 1
        heapq.heappush(self.queue, (stamp, kind, self.order, payload))

    def metadata(self, message):
        self.odometry(message.odometry, (message.boot, message.frame_epoch, message.config_revision),
                      message.sequence, (message.validity & 7) == 7, (message.validity & 0x38) == 0x38)

    def odometry(self, message, generation=(), seq=None, valid=True, velocity_valid=True):
        if self.core is None:
            return
        twist = message.twist.twist
        q = message.pose.pose.orientation
        norm = math.hypot(q.x, q.y, q.z, q.w)
        valid = (valid and message.header.frame_id == 'odom' and message.child_frame_id == 'base_link'
                 and abs(norm - 1) < .01)
        stamp = seconds(message.header.stamp)
        stationary = (velocity_valid and math.hypot(twist.linear.x, twist.linear.y) < .005
                      and abs(twist.angular.z) < math.radians(2))
        self.enqueue(stamp, 0, (OdomSample(stamp, odom_pose(message), generation, seq, valid),
                               message.header.stamp, stationary))

    def scan(self, message):
        if message.header.frame_id != self.laser_frame:
            return
        if self.core is None:
            try:
                transform = self.tf_buffer.lookup_transform(
                    'base_link', self.laser_frame, Time.from_msg(message.header.stamp)).transform
            except TransformException:
                return
            t, q = transform.translation, transform.rotation
            if not abs(math.hypot(q.x, q.y, q.z, q.w) - 1) < .01:
                return
            try:
                self.core = CourseFilter(self.walls, (t.x, t.y, yaw_from_quaternion(q)))
            except ValueError:
                return
            self.scan_inverted = 1 - 2 * (q.x*q.x + q.y*q.y) < 0
        self.enqueue(seconds(message.header.stamp), 1, message)

    def extract(self, scan):
        sign = -1 if self.scan_inverted else 1
        points, angles = wall_extract.points(sign * scan.angle_min, sign * scan.angle_increment, scan.ranges,
                                            max_range=min(12., scan.range_max))
        return wall_extract.extract(points, angles, gap_m=.16, min_points=18,
                                    include_endpoints=True)

    @staticmethod
    def fuse(core, stamp, observed):
        candidates = []
        for i, obs in enumerate(observed):
            args = (obs['ends'], math.radians(obs['normal_deg']), obs['d_m'],
                    obs['rms_m'], obs['n'], obs['length_m'])
            for wall in core.walls:
                cost = core.fuse(stamp, wall, *args, score_only=True)
                if cost is not False:
                    candidates.append((cost, i, wall.name, wall, args))
        used_observations, used_walls = set(), set()
        for cost, index, _, wall, args in sorted(candidates, key=lambda c: c[:3]):
            if index in used_observations or wall.name in used_walls:
                continue
            if any(other_index == index and other_name != wall.name and abs(other_cost - cost) < 1
                   for other_cost, other_index, other_name, _, _ in candidates):
                continue
            if core.fuse(stamp, wall, *args):
                used_observations.add(index)
                used_walls.add(wall.name)
        core.rejected += len(observed) - len(used_observations)
        core.rejected_scans = 0 if used_walls else core.rejected_scans + 1
        return used_walls

    def scan_odom(self, stamp):
        if self.latest is None or not self.latest.valid:
            return None
        future = min((e for e in self.queue if e[1] == 0), default=None)
        if future is None:
            return None
        after = future[3][0]
        gap = after.stamp - self.latest.stamp
        if not (0 < gap <= .05 and self.latest.stamp <= stamp <= after.stamp
                and after.valid and self.latest.generation == after.generation
                and (self.latest.sequence is None or after.sequence == ((self.latest.sequence + 1) & 0xffffffff))):
            return None
        delta = np.subtract(after.pose, self.latest.pose)
        delta[2] = wrap(delta[2])
        pose = np.asarray(self.latest.pose) + delta * ((stamp - self.latest.stamp) / gap)
        return (OdomSample(stamp, pose, self.latest.generation),
                float(np.linalg.norm(delta[:2])) / gap, abs(delta[2]) / gap)

    def tick(self):
        now = self.now()
        if self.core is None:
            self.publish(now)
            return
        if now < self.last_tick:
            self.queue.clear()
            self.scans.clear()
            self.latest = self.stationary_since = self.last_stamp = None
            self.processed = -math.inf
            self.core.invalidate()
        self.last_tick = now
        while self.queue and self.queue[0][0] <= now - self.lag:
            stamp, kind, _, payload = heapq.heappop(self.queue)
            self.processed = stamp
            if kind == 0:
                sample, msg_stamp, stationary = payload
                same = self.latest is not None and self.latest.generation == sample.generation
                if not stationary or not same or not sample.valid:
                    self.stationary_since = None
                elif self.stationary_since is None:
                    self.stationary_since = stamp
                self.latest, self.last_stamp = sample, msg_stamp
                self.core.predict(sample)
            else:
                at_scan = self.scan_odom(stamp)
                if at_scan is None:
                    self.late += 1
                    continue
                interpolated, speed, rate = at_scan
                # This prototype uses one pose per scan. Restrict motion during
                # acquisition until per-beam deskew is implemented and measured.
                duration = max(payload.scan_time, payload.time_increment * len(payload.ranges))
                if speed * duration > .015 or rate * duration > math.radians(.8):
                    self.core.rejected_scans += 1
                    continue
                self.core.advance(interpolated)
                if self.core.stamp == stamp:
                    self.last_stamp = payload.header.stamp
                observed = self.extract(payload)
                self.scans.append((stamp, observed))
                self.scans = self.scans[-4:]
                self.fuse(self.core, stamp, observed)
        self.publish(now)

    def set_origin(self, request, response):
        return self.initialize_origin((request.x, request.y, request.yaw), response)

    def set_laser_origin(self, request, response):
        if self.core is None:
            response.reason = 'laser mount TF required'
            return response
        laser = self.core.laser
        yaw = wrap(request.yaw - laser[2])
        if not np.isfinite((request.x, request.y, yaw)).all():
            response.reason = 'initial pose and ODOM must be valid'
            return response
        x, y = np.array((request.x, request.y)) - rotation(yaw) @ laser[:2]
        return self.initialize_origin((x, y, yaw), response)

    def initialize_origin(self, requested, response):
        if self.core is None:
            response.reason = 'laser mount TF required'
            return response
        if (self.latest is None or not self.latest.valid or self.stationary_since is None
                or self.latest.stamp - self.stationary_since < .5
                or self.now() - self.latest.stamp > self.lag + .1):
            response.reason = 'fresh stationary ODOM required'
            return response
        trial = CourseFilter(self.core.walls, self.core.laser)
        try:
            trial.initialize(self.latest, requested)
        except ValueError as error:
            response.reason = str(error)
            return response
        # Check every recent scan separately against the same declaration.
        if len(self.scans) < 3 or any(self.latest.stamp - t > .2 for t, _ in self.scans[-3:]):
            response.reason = 'three recent scans required'
            return response
        for _, observed in self.scans[-3:]:
            trial.initialize(self.latest, requested)
            if not self.fuse(trial, self.latest.stamp, observed):
                response.reason = 'declared pose does not match a surveyed wall'
                return response
        self.core.initialize(self.latest, requested)
        response.success = True
        response.reason = 'initialized'
        return response

    def mark(self, request, response):
        if request.id:
            response.success = True
            response.stamp = self.get_clock().now().to_msg()
            self.get_logger().info(f'evaluation mark {request.id!r} at {seconds(response.stamp):.6f}')
        return response

    def publish(self, now):
        msg = LocalizationStatus()
        msg.header.frame_id = 'course'
        msg.header.stamp = self.last_stamp if self.last_stamp is not None else self.get_clock().now().to_msg()
        msg.course_sha256 = self.course_hash
        msg.odom_meta = self.mode == 'metadata'
        if self.core is None:
            msg.status = 'UNINIT'
            self.status_pub.publish(msg)
            return
        state, axes, walls = self.core.status(now - self.lag)
        msg.status, msg.segment_id = state, self.core.segment
        if self.latest and msg.odom_meta:
            msg.boot, msg.frame_epoch, msg.config_revision = self.latest.generation
        msg.longitudinal_observed, msg.lateral_observed, msg.heading_observed = (k in axes for k in ('x', 'y', 'yaw'))
        msg.walls, msg.rejected, msg.late_messages = sorted(walls), self.core.rejected, self.late
        self.status_pub.publish(msg)
        if state in ('UNINIT', 'LOST'):
            return
        pose = PoseWithCovarianceStamped()
        pose.header = msg.header
        x, y, yaw = self.core.pose
        pose.pose.pose.position.x, pose.pose.pose.position.y = float(x), float(y)
        pose.pose.pose.orientation.z, pose.pose.pose.orientation.w = quaternion_yaw(yaw)
        cov = np.diag([0., 0., 1e6, 1e6, 1e6, 0.])
        cov[np.ix_([0, 1, 5], [0, 1, 5])] = self.core.cov
        pose.pose.covariance = cov.ravel().tolist()
        self.pose_pub.publish(pose)
        if self.tf is not None:
            transform = TransformStamped()
            transform.header = msg.header
            transform.child_frame_id = 'odom'
            odom = self.core.odom.pose
            angle = wrap(yaw - odom[2])
            offset = self.core.pose[:2] - rotation(angle) @ odom[:2]
            transform.transform.translation.x, transform.transform.translation.y = map(float, offset)
            transform.transform.rotation.z, transform.transform.rotation.w = quaternion_yaw(angle)
            self.tf.sendTransform(transform)


def main():
    rclpy.init()
    node = None
    try:
        node = Localizer()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node is not None:
            node.destroy_node()
        rclpy.try_shutdown()
