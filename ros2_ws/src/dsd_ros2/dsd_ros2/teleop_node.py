"""DualSense to operator samples. Central alone grants motion."""

from contextlib import suppress
import math
from time import monotonic, time_ns

from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.time import Time
from sensor_msgs.msg import JointState
from std_msgs.msg import Bool, ByteMultiArray, Float32MultiArray, UInt8MultiArray, UInt64MultiArray

from tools.constants.robot_constants import SAFETY_LIMITS
from tools.link import dsd_link as link
from tools.linux.v3_preflight import find_dualsense

from . import frames, octets, qos, run


HOME_HOLD_NS = 1_000_000_000


class TeleopMapper:
    def __init__(self, *, require_arm=False):
        self.require_arm = require_arm
        self.home_since = self.home_last = None
        self.seq = 0
        self.arm_ready = False
        self.toggle = True
        self.blocked = self.l1 = self.upper = False
        self.grip = 0

    def update(
        self,
        *,
        connected=True,
        options=False,
        circle=False,
        r1=False,
        l1=False,
        axes=(0.0, 0.0, 0.0),
        r_axis=None,
        stationary=False,
        feedback=None,
        toggle=False,
        other_buttons=False,
        home=False,
        drive_ok=True,
        now_ns=None,
    ):
        """Axes after deadband, before R1. Feedback is firmware Z/R/theta and grip."""
        self.seq += 1
        r_cmd = axes[1] if r_axis is None else r_axis
        neutral = not any(axes) and (r_axis is None or r_axis == 0.0)
        released = neutral and not (options or circle or l1 or r1 or toggle or home or other_buttons)
        action = goal = None
        if circle or not connected:
            action = link.STOP
            self.require_arm = True
        elif options and self.arm_ready and neutral and not (l1 or r1 or home or toggle or other_buttons):
            action = link.ARM
            self.require_arm = False
        if l1 and not self.l1 and not self.require_arm:
            self.upper = stationary and feedback is not None
            self.grip = 0
        if not l1 or r1 or not stationary or feedback is None or action == link.STOP:
            self.upper = False
        # Do not count callbacks that have queued up, or let an interrupted hold resume.
        if self.upper and home and neutral and not toggle:
            now_ns = time_ns() if now_ns is None else now_ns
            if self.home_last is None or not 0 <= now_ns-self.home_last < 60_000_000:
                self.home_since = now_ns
            self.home_last = now_ns
        else:
            self.home_since = self.home_last = None
        if self.upper:
            z, r, theta, grip = feedback
            if self.home_since is not None and now_ns-self.home_since >= HOME_HOLD_NS:
                # Held L1 + triangle: homing request, renewed every sample while held.
                goal = [z, r, theta, 0.0, 1.0]
            elif not home:
                if toggle and not self.toggle:
                    self.grip = 1 if (self.grip or grip) == 2 else 2
                goal = [z + axes[0], r + r_cmd, theta, float(self.grip), 0.0]
        self.blocked = l1 or (self.blocked and not neutral) or action == link.STOP
        # drive_ok: the upper body (own USB-CAN link) reports holding still.
        drive = r1 and not self.blocked and not self.require_arm and drive_ok
        self.l1, self.toggle = l1, toggle or not connected
        self.arm_ready = connected and released
        flags = (
            link.CONNECTED * connected
            | link.NEUTRAL * neutral
            | link.R1 * drive
            | link.L1 * l1
            | link.OPTIONS * options
            | link.CIRCLE * circle
        )
        payload = link.LAYOUT[link.TELEOP_INPUT].pack(self.seq, 0, flags, *(axes if drive else (0.0,) * 3))
        return payload, action, goal


class Teleop(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_teleop", **kwargs)
        self.device = None
        self.next_probe = 0.0
        self.allow_wait = self.declare_parameter("allow_wait_for_device", True).value
        self.mapper = TeleopMapper(require_arm=True)
        self.manual = self.declare_parameter("manual", True).value
        self.max_v_mps = float(self.declare_parameter("max_v_mps", 1.0).value)
        self.max_omega_rad_s = float(self.declare_parameter("max_omega_rad_s", 1.0).value)
        self.multi = self.declare_parameter("multi_trial", False).value
        self.multi_started = self.multi_stopped = self.multi_released = False
        self.multi_session = None
        self.multi_state = None
        self.multi_seen_at = 0
        self.multi_pressed_at = 0
        if self.multi and self.manual:
            raise ValueError("multi trial excludes manual operation")
        # With the upper_dm node, R1 passes only while /upper/drive_ok is fresh and true.
        self.require_upper = self.declare_parameter("require_upper_drive_ok", False).value
        self.upper_ok_at = 0
        self.requested = False
        self.feedback = None
        self.still_at = self.upper_at = 0
        self.pad = self.create_publisher(ByteMultiArray, "/cmd/teleop_input", qos.QOS_CMD_STREAM)
        self.mode = self.create_publisher(UInt8MultiArray, "/cmd/mode_req", qos.QOS_EVENT)
        self.goal = self.create_publisher(Float32MultiArray, "/cmd/upper_goal", qos.QOS_CMD_STREAM)
        self.create_subscription(Odometry, "/odom", self.odom, qos.QOS_STATE)
        self.create_subscription(JointState, "/joint_states", self.joints, qos.QOS_STATE)
        self.create_subscription(UInt64MultiArray, "/central/state", self.state, qos.QOS_STATE)
        self.create_subscription(Bool, "/upper/drive_ok", self.upper_ok, qos.QOS_CMD_STREAM)
        self.probe()
        if self.device is None:
            self.publish_sample(self.mapper.update(connected=False))
            if not self.allow_wait:
                self.destroy_node()
                raise RuntimeError("DualSense unavailable")
        self.timer = self.create_timer(0.02, self.poll)

    def probe(self):
        self.next_probe = monotonic() + 1.0
        try:
            self.device = find_dualsense()
            if self.multi and self.device is not None:
                from tools.fullrate.multi_plan import Pad
                self.device = Pad(self.device)
        except (OSError, ImportError) as exc:
            self.get_logger().warning(f"DualSense unavailable: {exc}", throttle_duration_sec=10.0)

    def close_device(self):
        device, self.device = self.device, None
        if device is not None:
            with suppress(OSError):
                device.close()

    def destroy_node(self):
        self.close_device()
        return super().destroy_node()

    def state(self, msg):
        if self.multi:
            _, epoch, state, _, ns, boot = msg.data
            self.multi_seen_at = ns
            self.multi_state = state
            if not self.multi_started:
                self.multi_session = (boot, epoch+1) if state == 0 and boot else None
            elif (state in (4,5) or (state==0 and self.multi_released)
                  or (state!=0 and (boot,epoch)!=self.multi_session)):
                self.multi_stopped = True
                self.publish_sample(self.mapper.update(connected=False))
            return
        if self.requested and msg.data[2] == 2:
            self.mode.publish(UInt8MultiArray(data=[link.RUN_TELEOP]))
            self.requested = False
        elif msg.data[2] in (4, 5):
            self.requested = False

    def upper_ok(self, msg, info):
        age = time_ns() - info["source_timestamp"]
        self.upper_ok_at = (self.get_clock().now().nanoseconds-age
                            if msg.data and 0 <= age < 150_000_000 else 0)

    def odom(self, msg):
        v = msg.twist.twist
        still = math.hypot(v.linear.x, v.linear.y) < 0.01 and abs(v.angular.z) < 0.02
        self.still_at = Time.from_msg(msg.header.stamp).nanoseconds if still else 0

    def joints(self, msg):
        p = dict(zip(msg.name, msg.position))
        if all(k in p for k in ("z_link", "r_link", "link", "gripper_link")):
            z_m, r_m, theta_rad, grip = frames.upper_urdf_joints_to_si(
                p["z_link"], p["r_link"], p["link"], p["gripper_link"]
            )
            self.feedback = frames.upper_si_to_fw(z_m, r_m, theta_rad, grip)
            self.upper_at = Time.from_msg(msg.header.stamp).nanoseconds

    def poll(self):
        if self.multi_stopped:
            return
        if self.device is None:
            if monotonic() < self.next_probe:
                return
            self.probe()
            if self.device is None:
                self.publish_sample(self.mapper.update(connected=False))
                return
        try:
            result = self.read_sample()
            if self.multi:
                result = self.multi_sample(result)
        except (OSError, RuntimeError) as exc:
            if self.multi_started:
                self.multi_stopped = True
            self.publish_sample(self.mapper.update(connected=False))
            self.close_device()
            self.next_probe = monotonic() + 1.0
            self.feedback = None
            self.still_at = self.upper_at = 0
            self.get_logger().warning(
                f"Multi trial stopped ({exc}); no automatic restart" if self.multi_stopped
                else f"DualSense input reset ({exc}), waiting for neutral and a new Options press"
            )
            return
        self.publish_sample(result)

    def multi_sample(self, result):
        # Only this explicitly selected autonomous profile uses the V3
        # trajectory-enable bit from a live neutral heartbeat (legacy multi).
        payload, action, _ = result
        fmt = link.LAYOUT[link.TELEOP_INPUT]
        seq, age, flags, *axes = fmt.unpack(payload)
        now = self.get_clock().now().nanoseconds
        if action == link.ARM:
            if self.multi_started or not self.multi_session:
                raise RuntimeError(
                    f"stale or repeated Options (started={self.multi_started}, "
                    f"session={self.multi_session})"
                )
            self.device.started = self.multi_started = True
            self.multi_pressed_at = now
        if not self.multi_started:
            return result
        if (action == link.STOP or not flags & link.CONNECTED or not flags & link.NEUTRAL
                or any(axes) or not 0 <= now-self.multi_seen_at < 150_000_000):
            raise RuntimeError("multi trial input or state expired")
        if self.multi_state == 0 and now-self.multi_pressed_at > 150_000_000:
            raise RuntimeError("multi trial ARM not accepted")
        enable = False
        if self.multi_state in (2,3) and not flags & link.OPTIONS:
            if self.require_upper and not 0 <= now-self.upper_ok_at < 150_000_000:
                raise RuntimeError("upper guard")
            enable = self.multi_released
            self.multi_released = True
        flags = link.CONNECTED | link.NEUTRAL | (link.R1 if enable else 0)
        return fmt.pack(seq,age,flags,0.,0.,0.), action, None

    def read_sample(self):
        from evdev import ecodes as e

        keys = set(self.device.active_keys())
        if e.BTN_TL in keys:
            self.upper_ok_at = 0  # any L1 activity voids drive_ok; a newer report is needed
        # Drain queued events before accepting a start or continuing motion.
        circle = False
        for _ in range(8):
            try:
                for ev in self.device.read():
                    if ev.type == e.EV_KEY and ev.code == e.BTN_EAST and ev.value:
                        circle = True
                    if self.multi and (
                        (self.multi_started and ev.type == e.EV_KEY and ev.code != e.BTN_START and ev.value)
                        or (ev.type == e.EV_SYN and ev.code == e.SYN_DROPPED)
                        or (self.multi_started and ev.type == e.EV_ABS and ev.code in (e.ABS_HAT0X,e.ABS_HAT0Y) and ev.value)
                    ):
                        raise RuntimeError(f"multi-trial input interrupted (type={ev.type}, code={ev.code}, val={ev.value})")
            except BlockingIOError:
                break
            if not self.multi:
                break
        else:
            raise RuntimeError("input backlog")

        def axis(code):
            a = self.device.absinfo(code)
            if a is None or a.max <= a.min:
                raise OSError("Invalid DualSense axis")
            value = 1.0 - 2.0 * (a.value - a.min) / (a.max - a.min)
            value = max(-1.0, min(1.0, value))
            return value if abs(value) > 0.2 else 0.0

        def hat_active(code):
            a = self.device.absinfo(code)
            if a is None or a.max <= a.min:
                return False
            value = 1.0 - 2.0 * (a.value - a.min) / (a.max - a.min)
            return abs(max(-1.0, min(1.0, value))) > 0.2

        now = self.get_clock().now().nanoseconds
        fresh = all(
            0 <= now - t < SAFETY_LIMITS["teleop_timeout_ms"] * 10**6
            for t in (self.still_at, self.upper_at)
        )
        # Linux reports the DualSense D-pad as two hat axes, outside active_keys().
        dpad = any(hat_active(code) for code in (e.ABS_HAT0X, e.ABS_HAT0Y))
        if self.multi_started and (dpad or keys - {e.BTN_START}):
            raise RuntimeError("unexpected multi-trial input")
        return self.mapper.update(
            now_ns=now,
            other_buttons=dpad or bool(keys - {e.BTN_START}),
            options=e.BTN_START in keys,
            circle=circle or e.BTN_EAST in keys,
            r1=e.BTN_TR in keys,
            l1=e.BTN_TL in keys,
            toggle=e.BTN_WEST in keys,
            home=e.BTN_NORTH in keys,
            drive_ok=not self.require_upper or (bool(self.upper_ok_at) and
                        0 <= now - self.upper_ok_at < SAFETY_LIMITS["teleop_timeout_ms"] * 10**6),
            stationary=self.manual and fresh,
            feedback=self.feedback,
            axes=(
                axis(e.ABS_Y) * self.max_v_mps,
                axis(e.ABS_X) * self.max_v_mps,
                axis(e.ABS_RX) * self.max_omega_rad_s,
            ),
            r_axis=axis(e.ABS_RY),
        )

    def publish_sample(self, result):
        payload, action, goal = result
        self.pad.publish(octets(payload))
        if action:
            self.mode.publish(UInt8MultiArray(data=[action]))
            self.requested = self.manual and action == link.ARM
        if goal:
            self.goal.publish(Float32MultiArray(data=goal))


def main():
    run(Teleop)


if __name__ == "__main__":
    main()
