"""Structured message codec: uses dsd_msgs when built, with typed JSON fallback for colcon-less dev."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from builtin_interfaces.msg import Time as RosTime
from geometry_msgs.msg import Point, Vector3
from std_msgs.msg import Header, String

try:
    from dsd_msgs import msg as dsd_msg

    HAS_DSD_MSGS = True
except ImportError:
    dsd_msg = None
    HAS_DSD_MSGS = False


# Contract enums (mirrors dsd_msgs/*.msg constants)
KIND_UNKNOWN, KIND_BALL, KIND_BASKET = 0, 1, 2
COLOR_UNKNOWN, COLOR_RED, COLOR_BLUE = 0, 1, 2
SOURCE_LIDAR, SOURCE_CAMERA, SOURCE_FUSED = 1, 2, 3
MODE_ODOM_ONLY, MODE_PARTIAL_WALL, MODE_FULL, MODE_LOST = 0, 1, 2, 3


@dataclass
class DetectedObjectData:
    kind: int
    color: int
    source: int
    x: float
    y: float
    z: float = 0.0
    radius_m: float = 0.0
    fit_rms_m: float = 0.0
    confidence: float = 1.0
    support_count: int = 0
    xy_covariance: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)


@dataclass
class DetectedObjectArrayData:
    stamp_ns: int
    frame_id: str
    objects: list[DetectedObjectData] = field(default_factory=list)


@dataclass
class TrackedTargetData:
    track_id: int
    kind: int
    color: int
    source_mask: int
    x: float
    y: float
    z: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    vz: float = 0.0
    xy_covariance: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    confidence: float = 1.0
    last_seen_ns: int = 0
    stationary: bool = True


@dataclass
class TrackedTargetArrayData:
    stamp_ns: int
    frame_id: str
    targets: list[TrackedTargetData] = field(default_factory=list)


@dataclass
class LocalizationStatusData:
    stamp_ns: int
    frame_id: str
    mode: int
    constrained_x: bool
    constrained_y: bool
    constrained_yaw: bool
    residual_m: float
    matched_points: int
    tf_published: bool


@dataclass
class DriveStateData:
    stamp_ns: int
    central_time_us: int
    steer_rad: list[float]
    wheel_rad_s: list[float]
    motor_current_a: list[float]
    unit_state: list[int]
    fault_code: list[int]
    can_tec: list[int]
    can_rec: list[int]


@dataclass
class UpperStateData:
    stamp_ns: int
    central_time_us: int
    z_m: float
    r_m: float
    theta_rad: float
    limit_flags: int
    gripper_state: int
    homed: bool
    guard_active: bool


@dataclass
class PowerStateData:
    stamp_ns: int
    central_time_us: int
    battery_v: float
    battery_a: float
    aux_v: float
    aux_a: float
    usb_drops: int
    can_drops: int


def _to_ros_time(ns: int) -> RosTime:
    sec, nsec = divmod(max(0, int(ns)), 10**9)
    return RosTime(sec=sec, nanosec=nsec)


def _from_ros_time(t: RosTime) -> int:
    return int(t.sec) * 10**9 + int(t.nanosec)


def _header(stamp_ns: int, frame_id: str) -> Header:
    return Header(stamp=_to_ros_time(stamp_ns), frame_id=frame_id)


def detected_array_ros_type():
    return dsd_msg.DetectedObjectArray if HAS_DSD_MSGS else String


def tracked_array_ros_type():
    return dsd_msg.TrackedTargetArray if HAS_DSD_MSGS else String


def localization_status_ros_type():
    return dsd_msg.LocalizationStatus if HAS_DSD_MSGS else String


def drive_state_ros_type():
    return dsd_msg.DriveState if HAS_DSD_MSGS else String


def upper_state_ros_type():
    return dsd_msg.UpperState if HAS_DSD_MSGS else String


def power_state_ros_type():
    return dsd_msg.PowerState if HAS_DSD_MSGS else String


def encode_detected_array(data: DetectedObjectArrayData):
    if HAS_DSD_MSGS:
        objs = [
            dsd_msg.DetectedObject(
                kind=int(o.kind),
                color=int(o.color),
                source=int(o.source),
                position=Point(x=float(o.x), y=float(o.y), z=float(o.z)),
                radius_m=float(o.radius_m),
                fit_rms_m=float(o.fit_rms_m),
                confidence=float(o.confidence),
                support_count=int(o.support_count),
                xy_covariance=[float(v) for v in o.xy_covariance],
            )
            for o in data.objects
        ]
        return dsd_msg.DetectedObjectArray(header=_header(data.stamp_ns, data.frame_id), objects=objs)
    return String(data=json.dumps(asdict(data), separators=(",", ":")))


def decode_detected_array(msg) -> DetectedObjectArrayData:
    if HAS_DSD_MSGS and isinstance(msg, dsd_msg.DetectedObjectArray):
        return DetectedObjectArrayData(
            stamp_ns=_from_ros_time(msg.header.stamp),
            frame_id=msg.header.frame_id,
            objects=[
                DetectedObjectData(
                    kind=int(o.kind),
                    color=int(o.color),
                    source=int(o.source),
                    x=float(o.position.x),
                    y=float(o.position.y),
                    z=float(o.position.z),
                    radius_m=float(o.radius_m),
                    fit_rms_m=float(o.fit_rms_m),
                    confidence=float(o.confidence),
                    support_count=int(o.support_count),
                    xy_covariance=tuple(float(v) for v in o.xy_covariance),
                )
                for o in msg.objects
            ],
        )
    raw = json.loads(msg.data)
    return DetectedObjectArrayData(
        stamp_ns=int(raw["stamp_ns"]),
        frame_id=str(raw["frame_id"]),
        objects=[
            DetectedObjectData(
                **{
                    **o,
                    "xy_covariance": tuple(float(v) for v in o["xy_covariance"]),
                }
            )
            for o in raw["objects"]
        ],
    )


def encode_tracked_array(data: TrackedTargetArrayData):
    if HAS_DSD_MSGS:
        targets = [
            dsd_msg.TrackedTarget(
                track_id=int(t.track_id),
                kind=int(t.kind),
                color=int(t.color),
                source_mask=int(t.source_mask),
                position=Point(x=float(t.x), y=float(t.y), z=float(t.z)),
                velocity=Vector3(x=float(t.vx), y=float(t.vy), z=float(t.vz)),
                xy_covariance=[float(v) for v in t.xy_covariance],
                confidence=float(t.confidence),
                last_seen=_to_ros_time(t.last_seen_ns),
                stationary=bool(t.stationary),
            )
            for t in data.targets
        ]
        return dsd_msg.TrackedTargetArray(header=_header(data.stamp_ns, data.frame_id), targets=targets)
    return String(data=json.dumps(asdict(data), separators=(",", ":")))


def decode_tracked_array(msg) -> TrackedTargetArrayData:
    if HAS_DSD_MSGS and isinstance(msg, dsd_msg.TrackedTargetArray):
        return TrackedTargetArrayData(
            stamp_ns=_from_ros_time(msg.header.stamp),
            frame_id=msg.header.frame_id,
            targets=[
                TrackedTargetData(
                    track_id=int(t.track_id),
                    kind=int(t.kind),
                    color=int(t.color),
                    source_mask=int(t.source_mask),
                    x=float(t.position.x),
                    y=float(t.position.y),
                    z=float(t.position.z),
                    vx=float(t.velocity.x),
                    vy=float(t.velocity.y),
                    vz=float(t.velocity.z),
                    xy_covariance=tuple(float(v) for v in t.xy_covariance),
                    confidence=float(t.confidence),
                    last_seen_ns=_from_ros_time(t.last_seen),
                    stationary=bool(t.stationary),
                )
                for t in msg.targets
            ],
        )
    raw = json.loads(msg.data)
    return TrackedTargetArrayData(
        stamp_ns=int(raw["stamp_ns"]),
        frame_id=str(raw["frame_id"]),
        targets=[
            TrackedTargetData(
                **{
                    **t,
                    "xy_covariance": tuple(float(v) for v in t["xy_covariance"]),
                }
            )
            for t in raw["targets"]
        ],
    )


def encode_localization_status(data: LocalizationStatusData):
    if HAS_DSD_MSGS:
        return dsd_msg.LocalizationStatus(
            header=_header(data.stamp_ns, data.frame_id),
            mode=int(data.mode),
            constrained_x=bool(data.constrained_x),
            constrained_y=bool(data.constrained_y),
            constrained_yaw=bool(data.constrained_yaw),
            residual_m=float(data.residual_m),
            matched_points=int(data.matched_points),
            tf_published=bool(data.tf_published),
        )
    return String(data=json.dumps(asdict(data), separators=(",", ":")))


def decode_localization_status(msg) -> LocalizationStatusData:
    if HAS_DSD_MSGS and isinstance(msg, dsd_msg.LocalizationStatus):
        return LocalizationStatusData(
            stamp_ns=_from_ros_time(msg.header.stamp),
            frame_id=msg.header.frame_id,
            mode=int(msg.mode),
            constrained_x=bool(msg.constrained_x),
            constrained_y=bool(msg.constrained_y),
            constrained_yaw=bool(msg.constrained_yaw),
            residual_m=float(msg.residual_m),
            matched_points=int(msg.matched_points),
            tf_published=bool(msg.tf_published),
        )
    return LocalizationStatusData(**json.loads(msg.data))


def encode_drive_state(data: DriveStateData):
    if HAS_DSD_MSGS:
        return dsd_msg.DriveState(
            header=_header(data.stamp_ns, "base_link"),
            central_time_us=int(data.central_time_us),
            steer_rad=[float(v) for v in data.steer_rad],
            wheel_rad_s=[float(v) for v in data.wheel_rad_s],
            motor_current_a=[float(v) for v in data.motor_current_a],
            unit_state=[int(v) for v in data.unit_state],
            fault_code=[int(v) for v in data.fault_code],
            can_tec=[int(v) for v in data.can_tec],
            can_rec=[int(v) for v in data.can_rec],
        )
    return String(data=json.dumps(asdict(data), separators=(",", ":")))


def encode_upper_state(data: UpperStateData):
    if HAS_DSD_MSGS:
        return dsd_msg.UpperState(
            header=_header(data.stamp_ns, "base_link"),
            central_time_us=int(data.central_time_us),
            z_m=float(data.z_m),
            r_m=float(data.r_m),
            theta_rad=float(data.theta_rad),
            limit_flags=int(data.limit_flags),
            gripper_state=int(data.gripper_state),
            homed=bool(data.homed),
            guard_active=bool(data.guard_active),
        )
    return String(data=json.dumps(asdict(data), separators=(",", ":")))


def encode_power_state(data: PowerStateData):
    if HAS_DSD_MSGS:
        return dsd_msg.PowerState(
            header=_header(data.stamp_ns, "base_link"),
            central_time_us=int(data.central_time_us),
            battery_v=float(data.battery_v),
            battery_a=float(data.battery_a),
            aux_v=float(data.aux_v),
            aux_a=float(data.aux_a),
            usb_drops=int(data.usb_drops),
            can_drops=int(data.can_drops),
        )
    return String(data=json.dumps(asdict(data), separators=(",", ":")))


@dataclass(frozen=True)
class PlannerStatusData:
    stamp_ns: int
    boot_id: int
    epoch: int
    goal_stamp_ns: int
    state: str
    reason: str


def planner_status_ros_type():
    return dsd_msg.PlannerStatus if HAS_DSD_MSGS else String


def encode_planner_status(data: PlannerStatusData):
    fields = asdict(data)
    if HAS_DSD_MSGS:
        return dsd_msg.PlannerStatus(header=_header(fields.pop("stamp_ns"), ""), **fields)
    return String(data=json.dumps(fields, separators=(",", ":")))


def decode_planner_status(msg) -> PlannerStatusData:
    if HAS_DSD_MSGS and isinstance(msg, dsd_msg.PlannerStatus):
        return PlannerStatusData(_from_ros_time(msg.header.stamp), msg.boot_id, msg.epoch,
                                 msg.goal_stamp_ns, msg.state, msg.reason)
    return PlannerStatusData(**json.loads(msg.data))
