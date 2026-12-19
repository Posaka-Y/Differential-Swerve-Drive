"""Single-cycle DEV4 ROS bridge. The local DualSense is the only start source."""

import json
import math
import struct
import time

from rclpy.parameter import Parameter
from std_msgs.msg import String
from tools.dev_drive import Session, controls, find_dualsense
from tools.dev_polarity import BASE, Calibration, cache_key, mask_of
from tools.link import dsd_link as link
from tools.linux.drive_polarity_probe import load_cache
from tools.tape_cycle import SPEED, Plan
from tools.trace_v3 import ENABLE, STARTS, TICK, SHORT, STATUS, unpack_group

from . import qos, run
from .central_bridge_node import CentralBridge


class RoundTripBridge(CentralBridge):
    def __init__(self):
        self.session = Session(SPEED, Calibration(emit=self.event))
        self.started = time.monotonic()
        super().__init__(roundtrip=True, parameter_overrides=[Parameter("transport", value="serial")])
        self.usb_blocks = []
        self.wire_observer = self.capture
        self.trace_started = self.stream_confirmed = False
        self.trace_last = -10.
        self.trace_request = -10.
        self.wire_pub = self.create_publisher(String, "/trial/usb", qos.QOS_STATE)
        self.create_timer(.02, self.publish_usb)
        self.ob_ready = True  # post-start clock exchanges are asynchronous
        self.report = self.create_publisher(String, "/trial/sample", qos.QOS_STATE)
        self.create_subscription(String, "/trial/recording", self.health, qos.QOS_STATE)
        self.run_id = self.declare_parameter("run_id", "").value
        self.recorded_at = self.cross_at = self.health_at = -math.inf
        self.control_missing = []
        self.first_stop = None
        if not self.run_id:
            raise ValueError("Use roundtrip.launch.py")
        self.pad = find_dualsense()
        if self.pad is None:
            raise RuntimeError("DualSense unavailable")
        self.cycle = None
        self.phase = "checking"
        self.pressed = self.r1_up = self.previous_options = False
        self.stopping = None
        self.error = None
        self.expected_mask = None
        self.start_boot = None
        self.create_timer(0.02, self.tick)

    def event(self, payload):
        self.get_logger().info(json.dumps(payload, ensure_ascii=False))

    def health(self, msg):
        row = json.loads(msg.data)
        if row["run_id"] != self.run_id or not self.health_at < row["mono"] <= time.monotonic():
            return
        self.health_at = row["mono"]
        self.control_missing = row.get("control_missing", [])
        # Older writers only report the combined health. Keep their stricter check.
        if not self.control_missing and (row["ok"] or (self.pressed and row.get("control_ok") is True)):
            self.recorded_at = self.health_at
        if row["ok"] and row["cross"]:
            self.cross_at = self.health_at

    def capture(self, direction, stamp, data):
        self.usb_blocks.append((direction, stamp, data.hex()))

    def publish_usb(self):
        if self.usb_blocks:
            self.wire_pub.publish(String(data=json.dumps(self.usb_blocks, separators=(",", ":"))))
            self.usb_blocks.clear()

    def _publish_batch(self, rx_ns, packets):
        # Reuse the DEV4 packet/epoch/feedback decoder and polarity ACK logic.
        packets = [record for p in packets for record in unpack_group(p)]
        now = rx_ns/1e9
        for p in packets:
            if p.type in (TICK, SHORT):
                self.trace_started = True
                self.trace_last = now
            if p.type == STATUS:
                self.stream_confirmed = True
        self.session.receive_packets(int((now-self.started)*1000), packets)
        return super()._publish_batch(rx_ns, packets)

    def transition(self, phase):
        if self.phase != phase:
            self.phase = phase
            self.get_logger().info(phase)

    def tick(self):
        s = self.session
        now = time.monotonic()
        ms = int((now - self.started) * 1000)
        if self.phase in ("aborted", "complete"):
            return
        reading = None
        raw_pad = None
        v = 0.0
        try:
            if self.stopping is not None:
                # An interrupted cycle is terminal even when firmware returns to OFF.
                if self.off_confirmed(now):
                    self.transition("aborted" if self.error else "complete")
                elif now - self.stopping > 2:
                    self.error = "未確認: 動力を物理遮断してください"
                    self.transition("aborted")
                    self.get_logger().error(self.error)
                return
            if (getattr(self,"wire_observer",None) and self.valid and now-self.trace_request>1.0
                    and not self.pressed and (self.trace_request<0 or not self.stream_confirmed or now-self.trace_last>.5)):
                self.send(ENABLE, struct.pack("<Q", self.boot))
                self.send(STARTS, struct.pack("<QQ", self.boot, self.epoch+1))
                self.trace_request = now
            reading = controls(self.pad)
            if reading is None:
                raise RuntimeError("input lost")
            if getattr(self, "wire_observer", None):
                raw_pad = dict(axes=[self.pad.absinfo(i).value for i in (0,1,2,3,4,5,16,17)],
                               keys=list(self.pad.active_keys()))
            options, r1, circle, axes = reading
            if circle or any(axes):
                raise RuntimeError("circle pressed" if circle else "unexpected stick input")
            faults = []
            if not self.valid or not self.sync.samples:
                faults.append("bridge or clock invalid")
            if not s.boot or (self.pressed and s.boot != self.start_boot):
                faults.append("central boot changed")
            if s.peer_mask != 15:
                faults.append(f"peer mask {s.peer_mask}")
            if not s.state or not s.odometry or s.last_rx is None or ms - s.last_rx >= 100:
                faults.append("central feedback stale")
            elif s.state[3]:
                faults.append(f"central flags {s.state[3]}")
            if not s.status or ms - s.drive_at >= 100:
                faults.append("drive feedback stale")
            elif any(s.status[16:19]):
                faults.append(f"drive errors {s.status[16:19]}")
            if not s.imu_odom_raw or ms - s.imu_at >= 100:
                faults.append("IMU feedback stale")
            elif s.imu_odom_raw[-1] & 5 != 5:
                faults.append("IMU quality invalid")
            if not 0 <= now - self.recorded_at < 0.6:
                if now - self.health_at >= 0.6:
                    faults.append("recorder heartbeat lost")
                else:
                    faults.append(f"recording stale {self.control_missing}")
            if ms > 180000:
                raise RuntimeError("trial timeout")
            if not self.pressed:
                if faults or ms < 3000 or now - self.cross_at >= 0.6:
                    s.released = False
                    self.transition("checking")
                    return
                if s.state[0] != 0 or s.state[2]:
                    raise RuntimeError("central not off")
                if self.phase == "checking":
                    key = cache_key(s, s.calibration.boot_id)
                    flips = load_cache(s.calibration.path, key, BASE) if key else None
                    if flips is None:
                        raise RuntimeError("calibrate drive polarity before the cycle")
                    self.expected_mask = mask_of(flips)
                    if self.wire_observer and not self.trace_started:
                        return
                    self.transition("中立でOptionsを1回")
                if r1:
                    raise RuntimeError("release R1 before start")
                if options and s.released:
                    self.pressed = True
                    self.start_boot, self.arm_time = s.boot, now
                    self.transition("arming")
            elif faults:
                raise RuntimeError(", ".join(faults))
            elif s.state[0] in (4, 5) or (s.state[0] == 0 and now - self.arm_time > 0.3):
                raise RuntimeError(f"central stopped (state={s.state[0]}, reason={s.state[1]})")
            elif options and not self.previous_options:
                raise RuntimeError("Options再押下")
            elif self.cycle is None:
                if s.state[0] == 2 and s.calibration.phase == "MANUAL":
                    if s.calibration.ack_mask != self.expected_mask:
                        raise RuntimeError("polarity not confirmed")
                    self.transition("中立でR1保持。3秒静止後に前進、折返しで3秒静止後に自動後退")
                    if not r1:
                        self.r1_up = True
                    elif self.r1_up:
                        self.cycle = Plan()
                elif now - self.arm_time > 6:
                    raise RuntimeError("始動期限")
                elif r1:
                    raise RuntimeError("R1 before polarity acknowledgement")
            self.previous_options = options
            if self.cycle is not None:
                if s.calibration.phase != "MANUAL" or s.calibration.ack_mask != self.expected_mask:
                    raise RuntimeError("polarity session lost")
                if not r1 or options or s.state[0] not in (2, 3):
                    raise RuntimeError("R1 released" if not r1 else "operator mode changed")
                v = self.cycle.update(now, s.odometry, s.status[4:7])
                self.transition(self.cycle.phase)
                if self.cycle.done:
                    self.stop(now)
                    return
                frame = s.poll(ms, (options, r1, circle, (v / SPEED, 0.0, 0.0)))
            else:
                frame = s.poll(ms, reading)
            if time.monotonic() - now >= 0.04:
                raise RuntimeError("expired controller input")
            for p in link.Decoder().feed(frame):
                if p.type not in (link.POLARITY_SET, link.TELEOP_INPUT):
                    raise RuntimeError("unexpected session frame")
                self.send(p.type, p.payload)
        except (RuntimeError, OSError, ValueError) as exc:
            self.error = str(exc)
            self.stop(now)
            self.get_logger().error(str(exc))
        finally:
            self.report.publish(
                String(
                    data=json.dumps(
                        {
                            "run_id": self.run_id,
                            "t": now,
                            "phase": self.phase,
                            "state": s.state,
                            "input": reading,
                            "raw_pad": raw_pad,
                            "mask": s.calibration.ack_mask,
                            "odometry": s.odometry,
                            "drive": s.status,
                            "imu_odom": s.imu_odom_raw,
                            "vx": v,
                            "x_ref": self.cycle.target if self.cycle else 0.0,
                            "windows": self.cycle.windows if self.cycle else {},
                            "leg_stops": self.cycle.leg_stops if self.cycle else {},
                            "off": self.off_confirmed(now),
                            "error": self.error,
                            "first_stop": self.first_stop,
                            "epoch": s.epoch,
                            "boot": s.boot,
                            "drops": self.decoder.drops,
                        }
                    )
                )
            )

    def stop(self, now):
        s = self.session
        if self.first_stop is None:
            ms = int((now - self.started) * 1000)
            self.first_stop = dict(
                t=now, phase=self.phase, cause=self.error or "cycle complete",
                state=s.state, boot=s.boot, epoch=s.epoch,
                central_age_ms=ms - s.last_rx if s.last_rx is not None else None,
                drive_age_ms=ms - s.drive_at if s.status else None,
                imu_age_ms=ms - s.imu_at if s.imu_odom_raw else None,
                control_missing=self.control_missing,
            )
        self.stop_stamp = s.odometry[0] if s.odometry else -1
        self.stopping = now
        self.transition("stopping")
        self.send_mode(link.STOP)

    def off_confirmed(self, now):
        s = self.session
        if self.stopping is None or not s.state or not s.status:
            return False
        after = (self.stopping - self.started) * 1000
        return (
            after < min(s.last_rx, s.drive_at)
            and s.odometry is not None
            and min(s.odometry[0], s.status[0]) > self.stop_stamp
            and (now - self.started) * 1000 - min(s.last_rx, s.drive_at) < 100
            and s.state[0] == s.state[2] == 0
            and not any(f & 1 for f in s.status[13:16])
        )

    def destroy_node(self):
        try:
            self.pad.close()
        finally:
            super().destroy_node()


def main():
    run(RoundTripBridge)
