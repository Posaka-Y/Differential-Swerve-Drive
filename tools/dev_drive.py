"""Local V3 chassis. No ROS, upper-body, odometry or LiDAR dependency."""
import argparse
from contextlib import suppress
import json
import math
from pathlib import Path
import sys
import tempfile
import time

from tools.constants.robot_constants import CONSTANTS_HASH, DRIVE
from tools.comm_loss import STOP, stage
from tools.dev_polarity import Calibration
from tools.link import dsd_link as link
from tools.linux.v3_preflight import find_dualsense

INSPECT_MS = 3000
STATES = ("動力OFF", "始動中", "準備完了", "走行中", "減速停止中", "異常停止")
REASONS = ("", "○・R1解放・停止要求", "入力途絶", "再接続", "駆動応答", "測位", "非常停止",
           "駆動または設定", "始動期限", "停止期限", "時計")


def message(state, mask, connected):
    if state is None:
        return "中央の応答待ち"
    op, reason, power, degraded = state
    parts = [STATES[op] if op < len(STATES) else f"状態 {op}", f"動力指令 {power}"]
    if reason:
        parts.append(REASONS[reason] if reason < len(REASONS) else f"理由 {reason}")
    if not connected:
        parts.append("DualSenseの接続待ち")
    if mask is None or mask & 7 != 7:
        parts.append(f"駆動の照合待ち（マスク {mask}）")
    elif not mask & 8 or degraded:
        parts.append("測位なし・縮退")
    if connected and mask is not None and mask & 7 == 7:
        if op == 0:
            parts.append("中立でOptions")
        elif op == 2:
            parts.append("中立でR1を保持して走行")
        elif op == 3:
            parts.append("○またはR1解放で停止")
    return "　".join(parts)


def max_speed():
    return DRIVE["planned_motor_rpm"] * DRIVE["drive_ratio"] * math.tau * DRIVE["wheel_radius_m"] / 60


def velocity(axes, limit):
    """Bound every module's speed even with simultaneous translation and yaw."""
    # Old parallel controls: right Y is signed travel, left X sets
    # the common direction. Right X requests a separate spin in place.
    throttle, steer, turn = axes
    if turn:
        return 0., 0., turn * limit / DRIVE["module_radius_m"]
    angle = steer * math.pi / 2
    return throttle * limit * math.cos(angle), throttle * limit * math.sin(angle), 0.


def controls(pad):
    from evdev import ecodes as e

    # Do not miss a release followed by a re-press within a single poll.
    release = circle = False
    for _ in range(8):
        try:
            for ev in pad.read():
                if ev.type == e.EV_SYN and ev.code == e.SYN_DROPPED:
                    return None
                if ev.type == e.EV_KEY:
                    release |= ev.code == e.BTN_TR and not ev.value
                    circle |= ev.code == e.BTN_EAST and bool(ev.value)
        except BlockingIOError:
            break
    else:
        return None
    keys = set(pad.active_keys())

    def stick(code):
        a = pad.absinfo(code)
        if not a or not a.min <= a.value <= a.max or a.min == a.max:
            raise OSError("DualSense axis")
        value = 1. - 2. * (a.value-a.min)/(a.max-a.min)
        return value if abs(value) > .1 else 0.

    axes = stick(e.ABS_RY), stick(e.ABS_X), stick(e.ABS_RX)
    return e.BTN_START in keys, e.BTN_TR in keys and not release, circle or e.BTN_EAST in keys, axes


class Session:
    def __init__(self, speed, calibration=None):
        self.calibration = calibration
        self.peers = self.polarity_ack = None
        self.drive_at = self.imu_at = -1000
        self.tag = self.epoch = 0
        self.speed = speed
        self.seq = self.sample = self.boot = self.drops = 0
        self.decoder = link.Decoder()
        self.state = self.status = self.peer_mask = None
        self.odometry = self.imu_odom_raw = None
        self.spin = False
        self.pending_since = None
        self.hello_at = -250
        self.last_rx = None
        self.released = False

    def receive(self, now, data):
        self.receive_packets(now, self.decoder.feed(data))

    def receive_packets(self, now, packets):
        for packet in packets:
            layout = link.LAYOUT.get(packet.type)
            if packet.flags or not layout or len(packet.payload) != layout.size:
                continue
            values = layout.unpack(packet.payload)
            if packet.type == link.HELLO:
                role, tag, profile, boot, epoch = values
                if role == 1 and profile == CONSTANTS_HASH and boot:
                    if self.boot != boot:
                        self.released = False
                        self.peers = self.polarity_ack = self.state = self.status = None
                        self.odometry = self.imu_odom_raw = self.peer_mask = None
                        if self.calibration:
                            self.calibration.reset()
                    self.tag, self.epoch = tag, epoch
                    self.boot = boot
                    self.last_rx = now
            elif packet.type == link.STATE_FAST and self.boot:
                self.last_rx = now
                self.state = values[7:11]
                self.odometry = values[:7]  # central us, x, y, yaw, vx, vy, omega
            elif packet.type == link.IMU_ODOM_RAW and self.boot:
                self.imu_odom_raw = values
                self.imu_at = now
            elif packet.type == link.POLARITY_ACK:
                self.polarity_ack = values
            elif packet.type == link.PEER_DIAG:
                self.peers = values
                self.peer_mask = values[-1]
            elif packet.type == link.DRIVE_STATE:
                self.status = values
                self.drive_at = now

    def frame(self, kind, *values):
        self.seq = (self.seq + 1) & 65535
        return link.encode(kind, self.seq, link.LAYOUT[kind].pack(*values))

    def teleop(self, flags, vx=0., vy=0., omega=0.):
        self.sample += 1
        return self.frame(link.TELEOP_INPUT, self.sample, 0, flags, vx, vy, omega)

    def select_axes(self, now, axes):
        throttle, steer, turn = axes
        # Same dominance, dwell and measured-speed interlock as canable_rc.
        want = self.spin
        if abs(steer) >= .3:
            want = False
        elif self.spin:
            if abs(throttle) >= .3 and abs(throttle) >= 2 * abs(turn):
                want = False
        elif abs(turn) >= .3 and abs(turn) >= abs(throttle):
            want = True
        if want != self.spin:
            if self.pending_since is None:
                self.pending_since = now
            if (now - self.pending_since < 150 or self.status is None or
                    not all(abs(v) < 15 for v in self.status[4:7])):
                return (0., 0., 0.)
            self.spin = want
        self.pending_since = None
        return (0., 0., turn) if self.spin else (throttle, steer, 0.)

    def poll(self, now, reading):
        if self.last_rx is not None and stage("OPERATOR", now - self.last_rx) == STOP:
            self.boot = 0
            self.state = self.status = self.peer_mask = None
            self.released = False
        if not self.boot:
            if now - self.hello_at >= 250:
                self.hello_at = now
                return self.frame(link.HELLO, 0, link.DEV_HOST, CONSTANTS_HASH, 0, 0)
            return b""
        if self.calibration and now >= INSPECT_MS:
            override = self.calibration.poll(self, now, reading)
            if override is not None:
                return override
        if reading is None:
            self.pending_since = None
            self.drops += 1
            self.released = False
            return b""  # let the real 150 ms input watchdog expire
        options, r1, circle, axes = reading
        neutral = not any(axes)
        if neutral and not (options or r1 or circle):
            self.released = True
        if now < INSPECT_MS:
            self.released &= not options
            # Prime the release edge only near the end of inspection.
            if now < INSPECT_MS-40 or options or r1 or circle or not neutral:
                return b""
        flags = link.CONNECTED | (link.NEUTRAL if neutral else 0)
        flags |= link.OPTIONS if self.released and options and not r1 and neutral else 0
        flags |= link.R1 if r1 else 0
        flags |= link.CIRCLE if circle else 0
        if circle:
            self.released = False
        if not r1 or circle:
            self.spin = False
            self.pending_since = None
        selected = self.select_axes(now, axes) if r1 and not circle else (0.,)*3
        v = velocity(selected, self.speed)
        if selected[1] and not selected[0]:
            # Zero twist: encode the requested heading without fake travel.
            flags |= (451 + round(selected[1] * 450)) << 6
        return self.teleop(flags, *v)


def run(args):
    import serial

    folder = args.robot_root / ".local/firmware/tests"
    folder.mkdir(exist_ok=True, parents=True)
    log = Path(tempfile.mkdtemp(dir=folder, prefix="dev-")) / "samples.jsonl"
    print(f"3秒点検中　上限 {args.speed:g} m/s　記録 {log}", flush=True)
    if args.ground or args.calibrate:
        print("接地校正：未校正時は中立R1保持で自動旋回します。○またはR1解放で中止。", flush=True)
    pad = None
    with log.open("x", buffering=1) as stream:
        while True:
            try:
                with serial.Serial("/dev/dsd-central", 115200, timeout=0, write_timeout=.02, exclusive=True) as port:
                    def event(data):
                        print(json.dumps(dict(ms=now, **data), ensure_ascii=False), file=stream)
                        if data["event"] == "calibration":
                            labels = {"SYNC":"静止・符号照合中", "WAIT":"接地校正：全操作を離してから中立でR1を保持",
                                      "ALIGN":"接線へ操舵", "RUN":"校正中。R1解放か○で中止",
                                      "BRAKE":"停止確認中", "MANUAL":"手動操作へ"}
                            print(labels[data["phase"]], "反転マスク", data["mask"], flush=True)
                        elif data["event"] == "polarity_abort":
                            print("校正中止", data["reason"], flush=True)

                    calibration = Calibration(args.ground, args.calibrate, emit=event)
                    session = Session(args.speed, calibration)
                    start = time.monotonic_ns()
                    next_poll = next_probe = next_log = 0
                    previous = None
                    try:
                        while True:
                            now = (time.monotonic_ns() - start) // 1_000_000
                            session.receive(now, port.read(4096))
                            if now >= next_poll:
                                next_poll = now + 20
                                if pad is None and now >= next_probe:
                                    next_probe = now + 1000
                                    pad = find_dualsense()
                                try:
                                    reading = controls(pad) if pad is not None else None
                                except OSError:
                                    with suppress(OSError):
                                        pad.close()
                                    pad = reading = None
                                packet = session.poll(now, reading)
                                if packet:
                                    port.write(packet)
                                state = (now >= INSPECT_MS, session.state, session.peer_mask, bool(pad))
                                if previous != state or now >= next_log:
                                    next_log = now + 100
                                    print(json.dumps(dict(ms=now, state=state, drive=session.status,
                                                          odometry=session.odometry, imu_odom_raw=session.imu_odom_raw,
                                                          input=reading, drops=session.decoder.drops,
                                                          missing=session.drops)), file=stream)
                                if state != previous and state[0] and calibration.phase in ("OFF", "MANUAL"):
                                    print(message(*state[1:]), flush=True)
                                previous = state
                            time.sleep(.001)
                    finally:
                        if session.boot:
                            with suppress(OSError, serial.SerialException):
                                port.write(session.frame(link.MODE_REQ, link.STOP, 1))
            except (OSError, serial.SerialException) as exc:
                print(f"中央の再接続待ち　{exc}", file=sys.stderr, flush=True)
                time.sleep(1)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--speed", type=float, default=.3, help="maximum module speed in m/s")
    parser.add_argument("--robot-root", type=Path, default=Path.cwd())
    parser.add_argument("--ground", action="store_true", help="接地時、未校正ならR1保持で極性を自動校正")
    parser.add_argument("--calibrate", action="store_true", help="脱着後の接地再校正。保存結果を使わない")
    args = parser.parse_args(argv)
    if not math.isfinite(args.speed) or not 0 < args.speed <= max_speed():
        parser.error(f"speed must be in (0, {max_speed():.3f}] m/s")
    try:
        return run(args)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
