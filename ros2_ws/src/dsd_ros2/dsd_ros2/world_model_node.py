"""World model / multi-sensor object tracker fusing LiDAR and camera detections in odom."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math

from builtin_interfaces.msg import Time as RosTime
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from visualization_msgs.msg import Marker, MarkerArray

from tools.localization.lidar_objects import BALL_D, BASKET_D

from . import contract_msgs as cm
from . import qos, run


@dataclass
class _Track:
    track_id: int
    kind: int
    color: int
    source_mask: int
    x: float
    y: float
    z: float
    vx: float
    vy: float
    var_x: float
    var_y: float
    confidence: float
    last_seen_ns: int
    stationary: bool


class OdomPoseHistory:
    """Interpolated odom_T_base pose buffer indexed by nanosecond timestamp."""

    def __init__(self, maxlen: int = 500):
        self.samples: deque[tuple[int, float, float, float]] = deque(maxlen=maxlen)

    def add(self, stamp_ns: int, x: float, y: float, yaw: float) -> None:
        self.samples.append((int(stamp_ns), float(x), float(y), float(yaw)))

    def lookup(self, stamp_ns: int) -> tuple[float, float, float]:
        if not self.samples:
            return 0.0, 0.0, 0.0
        if len(self.samples) == 1 or stamp_ns <= self.samples[0][0]:
            _, x, y, yaw = self.samples[0]
            return x, y, yaw
        if stamp_ns >= self.samples[-1][0]:
            _, x, y, yaw = self.samples[-1]
            return x, y, yaw
        prev = self.samples[0]
        for cur in self.samples:
            if cur[0] >= stamp_ns:
                dt = cur[0] - prev[0]
                a = 0.0 if dt <= 0 else (stamp_ns - prev[0]) / dt
                dyaw = (cur[3] - prev[3] + math.pi) % math.tau - math.pi
                return (
                    prev[1] + a * (cur[1] - prev[1]),
                    prev[2] + a * (cur[2] - prev[2]),
                    prev[3] + a * dyaw,
                )
            prev = cur
        _, x, y, yaw = self.samples[-1]
        return x, y, yaw


class WorldModelTracker:
    """Fuse base_link LiDAR and camera detections into odom-frame tracks with velocity."""

    def __init__(
        self,
        *,
        ball_gate_m: float = 0.08,
        basket_gate_m: float = 0.18,
        ttl_s: float = 1.5,
        stationary_speed_mps: float = 0.05,
        alpha: float = 0.5,
        beta: float = 0.25,
    ):
        self.ball_gate_m = ball_gate_m
        self.basket_gate_m = basket_gate_m
        self.ttl_ns = int(round(ttl_s * 1e9))
        self.stationary_speed_mps = stationary_speed_mps
        self.alpha = alpha
        self.beta = beta
        self.odom = OdomPoseHistory()
        self.tracks: dict[int, _Track] = {}
        self._next_id = 1

    def add_odom(self, stamp_ns: int, x: float, y: float, yaw: float) -> None:
        self.odom.add(stamp_ns, x, y, yaw)

    def _base_to_odom(self, stamp_ns: int, bx: float, by: float) -> tuple[float, float]:
        ox, oy, yaw = self.odom.lookup(stamp_ns)
        c, s = math.cos(yaw), math.sin(yaw)
        return ox + c * bx - s * by, oy + s * bx + c * by

    def _gate(self, kind: int) -> float:
        return self.ball_gate_m if kind == cm.KIND_BALL else self.basket_gate_m

    def ingest(self, batch: cm.DetectedObjectArrayData) -> cm.TrackedTargetArrayData:
        now_ns = batch.stamp_ns
        for det in batch.objects:
            if batch.frame_id == "base_link":
                wx, wy = self._base_to_odom(now_ns, det.x, det.y)
            else:
                wx, wy = det.x, det.y

            best_id = None
            best_dist = self._gate(det.kind)
            for tid, tr in self.tracks.items():
                if tr.kind != det.kind:
                    continue
                if det.color != cm.COLOR_UNKNOWN and tr.color != cm.COLOR_UNKNOWN and tr.color != det.color:
                    continue
                dt_s = max(0.0, (now_ns - tr.last_seen_ns) * 1e-9)
                px = tr.x + tr.vx * dt_s
                py = tr.y + tr.vy * dt_s
                d = math.hypot(wx - px, wy - py)
                if d <= best_dist:
                    best_dist = d
                    best_id = tid

            var_x = det.xy_covariance[0] if det.xy_covariance[0] > 0 else 1e-4
            var_y = det.xy_covariance[3] if det.xy_covariance[3] > 0 else 1e-4

            if best_id is None:
                tid = self._next_id
                self._next_id += 1
                self.tracks[tid] = _Track(
                    track_id=tid,
                    kind=det.kind,
                    color=det.color,
                    source_mask=int(det.source),
                    x=wx,
                    y=wy,
                    z=det.z,
                    vx=0.0,
                    vy=0.0,
                    var_x=var_x,
                    var_y=var_y,
                    confidence=det.confidence,
                    last_seen_ns=now_ns,
                    stationary=True,
                )
            else:
                tr = self.tracks[best_id]
                dt_s = max(0.0, (now_ns - tr.last_seen_ns) * 1e-9)
                pred_x = tr.x + tr.vx * dt_s
                pred_y = tr.y + tr.vy * dt_s
                rx, ry = wx - pred_x, wy - pred_y
                tr.x = pred_x + self.alpha * rx
                tr.y = pred_y + self.alpha * ry
                tr.z = det.z
                if dt_s >= 1e-3:
                    tr.vx = tr.vx + (self.beta / dt_s) * rx
                    tr.vy = tr.vy + (self.beta / dt_s) * ry
                tr.source_mask |= int(det.source)
                if det.color != cm.COLOR_UNKNOWN:
                    tr.color = det.color
                tr.var_x = 1.0 / (1.0 / tr.var_x + 1.0 / var_x)
                tr.var_y = 1.0 / (1.0 / tr.var_y + 1.0 / var_y)
                tr.confidence = min(1.0, max(tr.confidence, det.confidence))
                tr.last_seen_ns = now_ns
                tr.stationary = math.hypot(tr.vx, tr.vy) < self.stationary_speed_mps

        self.prune(now_ns)
        return self.snapshot(now_ns)

    def prune(self, now_ns: int) -> None:
        expired = [tid for tid, tr in self.tracks.items() if now_ns - tr.last_seen_ns > self.ttl_ns]
        for tid in expired:
            del self.tracks[tid]

    def snapshot(self, stamp_ns: int) -> cm.TrackedTargetArrayData:
        targets = [
            cm.TrackedTargetData(
                track_id=tr.track_id,
                kind=tr.kind,
                color=tr.color,
                source_mask=tr.source_mask,
                x=tr.x,
                y=tr.y,
                z=tr.z,
                vx=tr.vx,
                vy=tr.vy,
                vz=0.0,
                xy_covariance=(tr.var_x, 0.0, 0.0, tr.var_y),
                confidence=tr.confidence,
                last_seen_ns=tr.last_seen_ns,
                stationary=tr.stationary,
            )
            for tr in sorted(self.tracks.values(), key=lambda t: t.track_id)
        ]
        return cm.TrackedTargetArrayData(stamp_ns=stamp_ns, frame_id="odom", targets=targets)


def targets_to_markers(data: cm.TrackedTargetArrayData) -> MarkerArray:
    """Convert tracked targets to visualization-only MarkerArray."""
    sec, nsec = divmod(max(0, int(data.stamp_ns)), 10**9)
    stamp = RosTime(sec=sec, nanosec=nsec)
    clear = Marker(action=Marker.DELETEALL)
    clear.header.stamp = stamp
    clear.header.frame_id = data.frame_id
    result = [clear]
    for t in data.targets:
        is_ball = t.kind == cm.KIND_BALL
        m = Marker(
            ns="ball" if is_ball else "basket",
            id=int(t.track_id),
            type=Marker.SPHERE if is_ball else Marker.CYLINDER,
        )
        m.header.stamp = stamp
        m.header.frame_id = data.frame_id
        m.pose.position.x, m.pose.position.y, m.pose.position.z = t.x, t.y, t.z
        m.pose.orientation.w = 1.0
        m.scale.x = m.scale.y = BALL_D if is_ball else BASKET_D
        m.scale.z = BALL_D if is_ball else 0.04
        if t.color == cm.COLOR_RED:
            m.color.r, m.color.g, m.color.b, m.color.a = 0.95, 0.2, 0.2, 1.0
        elif t.color == cm.COLOR_BLUE:
            m.color.r, m.color.g, m.color.b, m.color.a = 0.2, 0.45, 0.95, 1.0
        elif is_ball:
            m.color.r, m.color.g, m.color.b, m.color.a = 1.0, 0.6, 0.1, 1.0
        else:
            m.color.r, m.color.g, m.color.b, m.color.a = 0.0, 0.85, 0.95, 0.8
        m.lifetime.nanosec = 500_000_000
        result.append(m)
    return MarkerArray(markers=result)


class WorldModel(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_world_model", **kwargs)
        self.tracker = WorldModelTracker()
        self.targets_pub = self.create_publisher(
            cm.tracked_array_ros_type(), "/perception/targets", qos.QOS_EVENT
        )
        self.markers_pub = self.create_publisher(MarkerArray, "/viz/perception_markers", qos.QOS_IMAGE)
        det_type = cm.detected_array_ros_type()
        self.create_subscription(Odometry, "/odom", self._on_odom, qos.QOS_STATE)
        self.create_subscription(det_type, "/perception/lidar_detections", self._on_detections, qos.QOS_EVENT)
        self.create_subscription(det_type, "/perception/camera_detections", self._on_detections, qos.QOS_EVENT)

    def _on_odom(self, msg: Odometry) -> None:
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        self.tracker.add_odom(
            Time.from_msg(msg.header.stamp).nanoseconds,
            p.x,
            p.y,
            2.0 * math.atan2(q.z, q.w),
        )

    def _on_detections(self, msg) -> None:
        snapshot = self.tracker.ingest(cm.decode_detected_array(msg))
        self.targets_pub.publish(cm.encode_tracked_array(snapshot))
        self.markers_pub.publish(targets_to_markers(snapshot))


def main():
    run(WorldModel)


if __name__ == "__main__":
    main()
