"""ROS projection of decoded Central telemetry."""
import json
import math
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from geometry_msgs.msg import Vector3
from nav_msgs.msg import Odometry
from rclpy.time import Time
from sensor_msgs.msg import Imu, JointState
from std_msgs.msg import (
    String,
    UInt64MultiArray,
)
from tools.firmware_v3.images import R10_TAG
from tools.link import dsd_link as link

from . import contract_msgs as cm
from . import frames, rotation, transform

JOINTS = [f"{kind}_link_{n}" for kind in ("steering", "wheel") for n in range(1, 4)]
JOINTS += ["z_link", "r_link", "link", "gripper_link"]
CLOCK_DEGRADED = 0x4000  # central_fusion.h FusionFlag
UPPER_READY, UPPER_GUARD = 2, 0x80  # firmware/upper_body/upper_canonical_core.h


class BridgeTelemetry:
    def publish_frame(self, kind, us, *v):
        self.telemetry.observe(kind, us, *v)
        ns = self.sync.host_ns(us) + self.ros_offset
        if kind == link.MOTOR_FEEDBACK:
            samples = link.motor_feedback(us, v)
            self.motor_feedback = (us, samples)
            if samples and self.ob_mode == "rotation":
                self.motor_frames.append(dict(t_central_us=us, epoch=self.epoch,
                                              central_boot=self.boot, samples=samples))
            return
        if kind == link.ROTATION_STATUS and self.ob_mode == "rotation":
            self.rotation_status = (us, *v)
            return
        stamp = Time(nanoseconds=ns).to_msg()
        if kind == link.STATE_FAST:
            self.refresh_led(us)
            x, y, yaw, vx, vy, w, state, reason, motor, flags, applied = v
            changed = getattr(self, "last_state", None) != (state, motor, flags)
            self.observe_state(us, state, motor, flags)
            capture = getattr(self, "capture", None)
            if (capture and capture.binding is None and self.valid and not motor and state == 0
                    and (self.ob_mode == "off" or self.ob_ready)):
                # One-shot reservation only. Never issue an ARM or repeat on reconnect.
                if self.build_id not in self.fullrate_tags or (capture.mode == "burst" and self.build_id == R10_TAG):
                    raise RuntimeError("full-rate capture requires compatible Central firmware")
                capture.central_tag = f"{self.build_id:08x}"
                capture.binding = (self.boot, self.epoch + 1)
                self.send(link.TRACE_STARTS if capture.mode=="burst" else link.TRACE_FULL,
                          link.FULL_REQUEST.pack(*capture.binding))
            degraded = bool(flags & CLOCK_DEGRADED)
            if degraded and not self.clock_degraded:
                # Central fell back from its crystal to HSI: the fitted rate no longer holds.
                self.get_logger().error(
                    "Central clock degraded (crystal lost); resetting time sync"
                )
                self.sync = link.TimeSyncEstimator()
                self.telemetry.residual = None
            self.clock_degraded = degraded
            m = Odometry(child_frame_id="base_link")
            m.header.stamp, m.header.frame_id = stamp, "odom"
            m.pose.pose.position.x, m.pose.pose.position.y = x, y
            m.pose.pose.orientation = rotation(yaw)
            m.twist.twist.linear.x, m.twist.twist.linear.y, m.twist.twist.angular.z = (
                vx,
                vy,
                w,
            )
            self.odom.publish(m)
            self.tf.sendTransform(
                transform(
                    stamp, "odom", "base_link", (x, y, 0.0), m.pose.pose.orientation
                )
            )
            self.state.publish(
                UInt64MultiArray(data=[us, self.epoch, state, applied, ns, self.boot])
            )
            if us >= self.next_diag or changed:
                self.next_diag = us + 100000
                status = DiagnosticStatus(
                    name="Central",
                    hardware_id=str(self.boot),
                    level=DiagnosticStatus.ERROR if state == 5 else DiagnosticStatus.OK,
                )
                fields = dict(
                    op_state=state,
                    op_reason=reason,
                    motor_en=motor,
                    degraded_flags=flags,
                    constants_hash=hex(self.hash),
                    drops=self.decoder.drops,
                    build_id=self.build_id,
                    boot_id=self.boot,
                    control_epoch=self.epoch,
                    polarity_mask=self.polarity_mask,
                    polarity_epoch=self.polarity_epoch,
                    **self.telemetry.fields(us, self.sync, self.build_id),
                    **self.power,
                )
                status.values = [
                    KeyValue(key=k, value=str(value)) for k, value in fields.items()
                ]
                self.diag.publish(DiagnosticArray(header=m.header, status=[status]))
        elif kind == link.POWER_DIAG:
            self.power = dict(
                zip(
                    (
                        "battery_v",
                        "aux_v",
                        "battery_a",
                        "aux_a",
                        "usb_drops",
                        "can_drops",
                    ),
                    v,
                )
            )
            self.power_state_pub.publish(
                cm.encode_power_state(
                    cm.PowerStateData(
                        stamp_ns=ns,
                        central_time_us=us,
                        battery_v=float(v[0]),
                        aux_v=float(v[1]),
                        battery_a=float(v[2]),
                        aux_a=float(v[3]),
                        usb_drops=int(v[4]),
                        can_drops=int(v[5]),
                    )
                )
            )
        elif kind == link.IMU_ODOM_RAW:
            self.sysid_raw = (us, v[:3], v[8], v[9:12])
            m = Imu()
            m.header.stamp, m.header.frame_id = stamp, "imu_link"
            m.orientation_covariance[0] = -1.0
            if self.child:
                m.linear_acceleration_covariance[0] = -1.0  # no SIL accelerometer
            m.linear_acceleration = Vector3(x=v[3], y=v[4], z=v[5])
            m.angular_velocity = Vector3(x=v[6], y=v[7], z=v[8])
            self.imu.publish(m)
        elif (
            kind == link.UPPER_STATE and self.forward_upper
        ):  # else upper_dm owns /state/upper
            z_mm, r_mm, theta_deg, limits, grip, guard = v
            z_m, r_m, theta_rad, grip_i = frames.upper_fw_to_si(
                z_mm, r_mm, theta_deg, grip
            )
            self.upper = frames.upper_si_to_urdf_joints(z_m, r_m, theta_rad, grip_i)
            self.upper_state_pub.publish(
                cm.encode_upper_state(
                    cm.UpperStateData(
                        stamp_ns=ns,
                        central_time_us=us,
                        z_m=z_m,
                        r_m=r_m,
                        theta_rad=theta_rad,
                        limit_flags=int(limits),
                        gripper_state=grip_i,
                        # state_guard: low 7 bits IDLE 0 / HOMING 1 / READY 2, bit 7 Z-R guard.
                        homed=(guard & 0x7F) == UPPER_READY,
                        guard_active=bool(guard & UPPER_GUARD),
                    )
                )
            )
        elif kind == link.DRIVE_STATE:
            dt = (us - (self.last_drive if self.last_drive is not None else us)) * 1e-6
            self.last_drive = us
            rates = [rpm * math.tau / 60 for rpm in v[3:6]]
            self.wheels = [a + b * dt for a, b in zip(self.wheels, rates)]
            steer_rad = list(map(math.radians, v[:3]))
            drive_pos = steer_rad + self.wheels
            m = JointState(
                name=JOINTS if self.upper else JOINTS[:6],
                position=drive_pos + (self.upper if self.upper else []),
            )
            m.header.stamp = stamp
            self.joints.publish(m)
            currents = [
                (abs(v[6 + 2 * i]) + abs(v[7 + 2 * i])) * 1e-3 for i in range(3)
            ]
            self.drive_state_pub.publish(
                cm.encode_drive_state(
                    cm.DriveStateData(
                        stamp_ns=ns,
                        central_time_us=us,
                        steer_rad=steer_rad,
                        wheel_rad_s=rates,
                        motor_current_a=currents,
                        unit_state=list(map(int, v[12:15])),
                        fault_code=list(map(int, v[15:18])),
                        can_tec=list(map(int, v[18:21])),
                        can_rec=list(map(int, v[21:24])),
                    )
                )
            )
            ia = [x * 1e-3 for x in v[6:12:2]]
            ib = [x * 1e-3 for x in v[7:12:2]]
            payload = {
                "t_central_us": us,
                "steer_rad": steer_rad,
                "wheel_rad_s": rates,
                "current_a_cmd_a": ia,
                "current_b_cmd_a": ib,
                "current_cmd_a": [(a - b) * 0.5 for a, b in zip(ia, ib)],
            }
            if self.motor_feedback is not None:
                if self.motor_feedback[0] == us:
                    payload["motor_feedback"] = self.motor_feedback[1]
                self.motor_feedback = None
            if self.sysid_raw is not None:
                raw_us, speeds, gyro_z, _residual = self.sysid_raw
                if 0 <= us - raw_us <= 100_000:
                    payload.update(zip(("j4_m_s", "j5_m_s", "j6_m_s"), speeds))
                    payload["gyro_rad_s"] = gyro_z
            self.sysid_pub.publish(
                String(data=json.dumps(payload, separators=(",", ":")))
            )
