"""Host command arbitration. No ROS or transport dependencies."""
import time

from tools.constants.robot_constants import SAFETY_LIMITS
from tools.link import dsd_link as link
from .polarity_probe import PolaritySession, load_cache

TIMEOUT = SAFETY_LIMITS["teleop_timeout_ms"]


def fresh(info, age=0):
    return 0 <= time.time_ns() - info["source_timestamp"] < (TIMEOUT - age) * 10**6


class BridgePolicy:
    ground = False
    sysid = False

    def configure_policy(self, source, ground=False, cached=False):
        self.source, self.ground, self.use_cache = source, ground, cached or ground
        self.boot = self.epoch = self.sample = self.req = 0
        self.valid = False
        self.restore_session = self.manual_arm = None
        self.pending_teleop_run = 0
        if self.source not in (
            "auto_exclusive",
            "teleop",
            "twist",
            "trial",
            "mission",
            "probe",
        ):
            raise ValueError("invalid control_source")
        self.owner = None
        self.polarity_mask = self.polarity_epoch = self.polarity_stamp = 0
        self.pending_polarity = None
        self.fast_us = self.fast_at = self.pad_at = self.spin_at = 0
        self.spin = 0.0
        self.probe_stopped = self.probing = False
        self.ground_arm = None

    def bind(self, boot, epoch):
        if self.ground_arm and ((self.pad_at and self.ground) or (boot, epoch) != self.ground_arm):
            self.stop_probe()
        if boot != self.boot:
            self.polarity_stamp = 0
        if self.manual_arm and (self.restore_session or (boot, epoch) != self.manual_arm):
            self.manual_arm = None
        self.reset_power()
        self.fast_us = self.spin = self.spin_at = 0
        if not self.manual_arm:
            self.pad_at = 0
        self.boot, self.epoch = boot, epoch

    def observe_state(self, us, state, motor, flags):
        self.fast_us, self.fast_at = us, time.monotonic()
        self.last_state = state, motor, flags
        if self.manual_arm and self.restore_session and not self.held():
            self.manual_arm = None
            self.reset_power()
            self.send_mode(link.STOP)
        if not motor:
            if self.restore_session:
                self.manual_arm = None
            self.reset_power()
        if self.source == "teleop" and self.use_cache and state == 2 and motor:
            self.ready(us)
        if self.source == "probe" and state in (4, 5):
            self.spin = self.spin_at = self.pad_at = 0
            self.probe_stopped = True

    def allows(self, kind, data):
        waiting = self.ob_mode in ("manual", "rotation") and not self.ob_ready
        if (self.ob_mode == "inspect" or waiting) and kind not in (
            link.HELLO,
            link.TIME_SYNC,
        ):
            return False
        if self.ob_mode == "clear_fault":
            if kind not in (link.HELLO, link.TIME_SYNC, link.MODE_REQ):
                return False
            if kind == link.MODE_REQ and data[0] not in (link.STOP, link.CLEAR_FAULT):
                return False
        if self.ob_mode == "rotation" and kind == link.POLARITY_SET:
            # Only the supervised SysID runner may restore a verified mask.
            return (
                self.sysid and self.valid and self.last_state == (2, 1, 0)
                and 0 < self.fast_us and 0 <= time.monotonic() - self.fast_at < .1
                and self.pending_polarity is not None
                and self.pending_polarity == (self.boot, self.epoch, self.fast_us, load_cache(self.boot))
                and data == link.LAYOUT[kind].pack(*self.pending_polarity)
            )
        if self.ob_mode == "rotation" and kind not in (
            link.HELLO,
            link.TIME_SYNC,
            link.ROTATION_SETUP,
            link.TRACE_FULL,
            link.TRACE_STARTS,
            link.TELEOP_INPUT,
            link.MODE_REQ,
        ):
            return False
        if (
            self.ob_mode in ("manual", "rotation")
            and kind == link.MODE_REQ
            and data[0] not in (link.ARM, link.RUN_TELEOP, link.STOP)
        ):
            return False
        return (
            self.valid
            or kind in (link.HELLO, link.TIME_SYNC)
            or (kind == link.MODE_REQ and data[0] == link.STOP)
        )

    def send_mode(self, action):
        self.req += 1
        self.send(link.MODE_REQ, link.LAYOUT[link.MODE_REQ].pack(action, self.req))

    def claim(self, source):
        # Autonomous modes retain the physical pad heartbeat and STOP, but
        # prohibit RUN_TELEOP. Never switch manual streams on timeout.
        if self.source == "auto_exclusive":
            self.owner = self.owner or source
            return self.owner == source
        return source == self.source or (
            source == "teleop" and self.source in ("trial", "mission")
        )

    def stop_probe(self):
        self.probe_stopped = True
        self.spin = self.spin_at = self.pad_at = 0
        self.pending_polarity = None
        self.send_mode(link.STOP)

    def held(self):
        return (
            not self.probe_stopped
            and 0 <= time.time_ns() - self.pad_at < TIMEOUT * 10**6
        )

    def polarity(self, msg, info):
        if (
            self.valid
            and self.held()
            and fresh(info)
            and msg.data <= 7
            and not self.spin
            and self.fast_us > self.polarity_stamp
            and self.last_state[:2] == (2, 1)
            and time.monotonic() - self.fast_at < 0.1
            and self.pending_polarity is None
        ):
            self.polarity_stamp = self.fast_us
            self.pending_polarity = (self.boot, self.epoch, self.fast_us, msg.data)
            self.send(
                link.POLARITY_SET,
                link.LAYOUT[link.POLARITY_SET].pack(*self.pending_polarity),
            )

    def probe_twist(self, msg, info):
        if self.ground and not self.probing:
            return
        w = msg.twist.angular.z
        if (
            self.valid
            and self.held()
            and fresh(info)
            and msg.header.frame_id == "base_link"
            and abs(w) <= 0.55
            and (
                not w
                or (
                    self.polarity_epoch == self.epoch
                    and self.epoch
                    and self.pending_polarity is None
                )
            )
        ):
            self.spin, self.spin_at = w, info["source_timestamp"]

    def sim_input(self, msg, info):
        # Only a pipe bridge subscribes. Synthetic ARM never enters /cmd/mode_req.
        if not fresh(info) or self.probe_stopped:
            return
        self.teleop(msg, info)
        if self.sample == 5 and not self.probe_stopped:
            self.ground_arm = self.boot, self.epoch + 1
            self.send_mode(link.ARM)

    def reset_power(self):
        self.pending_teleop_run = self.polarity_mask = self.polarity_epoch = 0
        self.pending_polarity = self.restore_session = None

    def ready(self, us):
        if self.manual_arm != (self.boot, self.epoch):
            return
        if self.restore_session is None:
            self.restore_session = PolaritySession(self.manual_arm, restore_only=True)
            self.restore_started = us
        c = self.restore_session
        if c.phase == "ACK" and us - self.restore_started > 400_000:
            c.abort("POLARITY_ACK timeout")
        if c.phase == "ABORT":
            self.manual_arm = None
            self.reset_power()
            return self.send_mode(link.STOP)
        mask = c.restore(us)
        if mask is not None:
            self.pending_polarity = (*self.manual_arm, us, mask)
            self.send(link.POLARITY_SET, link.LAYOUT[link.POLARITY_SET].pack(*self.pending_polarity))

    def acknowledge(self, values):
        if (values != self.pending_polarity or values[:2] != (self.boot, self.epoch)
                or self.last_state[:2] != (2, 1) or time.monotonic()-self.fast_at >= .1):
            return False
        boot, epoch, stamp, mask = values
        self.pending_polarity = None
        self.polarity_mask, self.polarity_epoch = mask, epoch
        if self.source == "teleop" and self.use_cache:
            c = self.restore_session
            if not c or self.manual_arm != c.binding:
                return False
            c.accept(*values)
            c.restore(stamp)
            if self.pending_teleop_run == epoch and c.phase == "DONE":
                self.pending_teleop_run = 0
                self.send_mode(link.RUN_TELEOP if self.held() else link.STOP)
        return True

    def mode(self, msg, info):
        action = list(msg.data)
        if action == [link.STOP]:
            self.pending_teleop_run = 0
        if action == [link.RUN_PROBE] and not self.ground and self.source != "probe":
            return
        if self.ground:
            if action == [link.STOP]:
                # A missing pad during launch may still be attached before ARM.
                return self.stop_probe() if self.ground_arm else self.send_mode(link.STOP)
            if self.probe_stopped or not fresh(info):
                return
            if action == [link.ARM]:
                if self.ground_arm or not self.valid or not self.fast_us or self.last_state[0] != 0:
                    return self.stop_probe()
                self.ground_arm = self.boot, self.epoch + 1
            elif action in ([link.RUN_PROBE], [link.RUN_TRAJ]):
                if (self.ground_arm != (self.boot, self.epoch) or not self.held()
                        or self.last_state[:2] != (2, 1) or self.pending_polarity or self.spin
                        or time.monotonic() - self.fast_at >= .1):
                    return self.stop_probe()
                if action == [link.RUN_PROBE]:
                    if self.probing:
                        return self.stop_probe()
                    self.probing = True
                else:
                    if (not self.epoch or self.polarity_epoch != self.epoch
                            or self.polarity_mask != load_cache(self.boot)):
                        return self.stop_probe()
                    self.probing = False
            else:
                return
        if self.source == "teleop" and self.use_cache:
            if action == [link.STOP]:
                self.manual_arm = None
                self.reset_power()
            elif action == [link.ARM] and fresh(info):
                if not self.valid or not self.fast_us or self.last_state[0] != 0:
                    return
                self.manual_arm = self.boot, self.epoch + 1
            elif action == [link.RUN_TELEOP]:
                if (not fresh(info) or self.manual_arm != (self.boot, self.epoch)
                        or self.last_state[:2] != (2, 1) or not self.held()
                        or time.monotonic() - self.fast_at >= .1):
                    return
                if not self.restore_session or self.restore_session.phase != "DONE":
                    self.pending_teleop_run = self.epoch
                    return
        if self.source == "probe":
            if list(msg.data) == [link.STOP]:
                return self.stop_probe()
            if action == [link.ARM] and fresh(info):
                if self.ground_arm or not self.fast_us or self.last_state[0] != 0:
                    return self.stop_probe()
                self.ground_arm = self.boot, self.epoch + 1
            if action == [link.RUN_PROBE] and (
                    self.ground_arm != (self.boot, self.epoch) or not self.held()
                    or self.last_state[:2] != (2, 1)):
                return
            if self.probe_stopped or list(msg.data) not in (
                [link.ARM],
                [link.RUN_PROBE],
            ):
                return
        if list(msg.data) == [link.RUN_TELEOP] and self.source in ("trial", "mission"):
            return
        if list(msg.data) == [link.RUN_TRAJ] and self.source in ("twist", "teleop"):
            return
        if len(msg.data) == 1 and (msg.data[0] == link.STOP or fresh(info)):
            self.send_mode(msg.data[0])

    def chunk(self, msg):
        if self.source in ("twist", "teleop", "probe"):
            return
        if link.CHUNK.size <= len(msg.data) <= 240:
            self.send(link.TRAJECTORY_CHUNK, b"".join(msg.data))

    def teleop(self, msg, info):
        if len(msg.data) == link.LAYOUT[link.TELEOP_INPUT].size:
            payload = b"".join(msg.data)
            seq, age, flags, *axes = link.LAYOUT[link.TELEOP_INPUT].unpack(payload)
            sample_at = info["source_timestamp"] - age * 10**6
            delay = time.time_ns() - info["source_timestamp"]
            age = min(65535, age + delay // 1_000_000)
            if self.source == "teleop" and self.use_cache:
                if (delay < 0 or age >= TIMEOUT or not flags & link.CONNECTED
                        or flags & link.CIRCLE or (self.manual_arm and self.pad_at and not self.held())):
                    self.manual_arm = None
                    self.reset_power()
                    self.pad_at = 0
                    return self.send_mode(link.STOP)
                self.pad_at = sample_at
            if delay < 0 or age >= TIMEOUT:
                if self.source == "probe" or (self.ground and self.ground_arm):
                    return self.stop_probe()
                if self.source != "twist" and self.owner != "twist":
                    self.send_mode(link.STOP)
                return
            if self.source == "probe" or self.ground:
                held = (
                    flags & link.CONNECTED
                    and flags & link.R1
                    and not flags & (link.L1 | link.CIRCLE)
                )
                if self.ground:
                    held = (self.ground_arm == (self.boot, self.epoch)
                            and flags == link.CONNECTED | link.NEUTRAL | link.R1 and not any(axes))
                    if self.ground_arm and (any(axes) or flags not in (
                            link.CONNECTED | link.NEUTRAL, link.CONNECTED | link.NEUTRAL | link.R1)):
                        return self.stop_probe()
                if self.probe_stopped:
                    return
                if (flags & link.CIRCLE and not self.ground) or (
                    self.pad_at and (not held or not self.held())
                ):
                    return self.stop_probe()
                self.pad_at = sample_at if held else 0
                if (
                    self.spin
                    and not 0 <= time.time_ns() - self.spin_at < TIMEOUT * 10**6
                ):
                    return self.stop_probe()
                axes = (0.0, 0.0, self.spin if held else 0.0)
                if axes[2]:
                    flags &= ~link.NEUTRAL
                elif held:
                    flags |= link.NEUTRAL
            elif not self.claim("teleop"):
                return
            payload = link.LAYOUT[link.TELEOP_INPUT].pack(seq, age, flags, *axes)
            self.sample = max(self.sample, seq)
            self.send(link.TELEOP_INPUT, payload)
