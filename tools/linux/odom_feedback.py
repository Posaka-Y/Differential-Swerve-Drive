"""ODOM (F405 gyro-fused pose) feedback for the manual RC runner.

Source: F405 ODOM_STATE 0x304 (sensor-v2, config>=3: yaw from bias-corrected
gyro, translation from the measuring wheels). It reaches the mini PC through
the Central V2 USB monitor (`odom-bin` stream). This module never sends
actuator commands and never grants permission: on stale/invalid/changed-boot
data it returns no correction and the runner falls back to the open-loop
behaviour it had before.

Two loops, both in the body yaw domain (CCW positive, same as ODOM_STATE):
- HeadingHold: while travelling in parallel steer without a spin request,
  holds the yaw captured when travel started (straightness).
- SpinRate: in-place spin follows the stick yaw-rate request using the
  measured yaw rate (PI on top of the open-loop wheel speed).

Sign safety: the spin heading model may be 180deg off (robot spins the other
way, see canable_rc.spin_headings), which would turn either loop into
positive feedback. YawSignCheck confirms the sign from the first spin that
actually rotates; the loops stay off until confirmed (or the operator passes
a verified sign), and any confirmed disagreement disables feedback for the
session. HeadingHold additionally gives up if the error keeps growing while
its correction is saturated.
"""
import json
import math
import struct
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'odom'))
from sensor_v2 import Decoder  # noqa: E402  (verbatim copy of origin/main tools/odom)

# Tangential wheel rpm produced by 1 rad/s of body rotation.
MODULE_RADIUS_M = 0.250
WHEEL_RADIUS_M = 0.0325
RPM_PER_RAD_S = MODULE_RADIUS_M / WHEEL_RADIUS_M * 60.0 / (2.0 * math.pi)

POSE_ID = 0x304
YAW_VALID = 1 << 2
YAW_RATE_VALID = 1 << 5
GYRO_USED = 1 << 1
STALE_S = 0.060         # pose is 100Hz; 6 periods of silence = no feedback

# Central V2 monitor binary record (tools/odom/central_v2_odom.py on the
# central bring-up worktree): 0x00, tick_ms u32, id u16, len u8, data[8].
# Other lines are JSON status terminated by '\n'.
CENTRAL_RECORD = struct.Struct('<BIHB8s')


def central_records(buffer):
    """Yield (tick_ms, can_id, payload) or dict status from a bytearray; consumes it."""
    while buffer:
        if buffer[0] == 0:
            if len(buffer) < CENTRAL_RECORD.size:
                return
            _, tick, ident, length, payload = CENTRAL_RECORD.unpack_from(buffer)
            del buffer[:CENTRAL_RECORD.size]
            if length > 8 or ident > 0x7FF:
                raise ValueError('invalid Central V2 CAN record')
            yield tick, ident, bytes(payload[:length])
        else:
            end = buffer.find(b'\n')
            if end == -1:
                if len(buffer) > 4096:
                    raise ValueError('unterminated Central V2 status line')
                return
            line = bytes(buffer[:end])
            del buffer[:end + 1]
            try:
                yield json.loads(line)
            except ValueError:
                continue


@dataclass(frozen=True)
class PoseSample:
    yaw_deg: float
    yaw_rate_degps: float
    vx_mps: float
    vy_mps: float
    generation: tuple
    received_s: float
    flags: int
    validity: int


def pose_from_record(record, received_s) -> Optional[PoseSample]:
    """Decoder output for 0x304 -> PoseSample if yaw/yaw-rate are gyro-based and valid."""
    if record is None or record['id'] != hex(POSE_ID):
        return None
    v = record['value']
    need = YAW_VALID | YAW_RATE_VALID
    if v['validity'] & need != need or not v['flags'] & GYRO_USED:
        return None
    return PoseSample(v['yaw_deg'], v['yaw_degps'], v['vx_mps'], v['vy_mps'],
                      (record['boot'], record['frame_epoch'], record['config_revision']),
                      received_s, v['flags'], v['validity'])


class OdomFeed:
    """Background reader of the Central V2 USB ODOM stream (exclusive port)."""

    def __init__(self, port, clock=time.monotonic):
        self.port = str(port)
        self.clock = clock
        self.decoder = Decoder()
        self._lock = threading.Lock()
        self._latest: Optional[PoseSample] = None
        self._stop = threading.Event()
        self._thread = None
        self.error = None
        self.status = None

    def start(self):
        import serial  # only needed with real hardware
        self._link = serial.Serial(self.port, 115200, timeout=0.02, exclusive=True)
        self._link.reset_input_buffer()
        self._link.write(b'odom-bin\n')
        self._thread = threading.Thread(target=self._run, name='odom-feed', daemon=True)
        self._thread.start()

    def _run(self):
        pending = bytearray()
        try:
            while not self._stop.is_set():
                pending.extend(self._link.read(max(1, min(self._link.in_waiting, 4096))))
                for record in central_records(pending):
                    if isinstance(record, dict):
                        self.status = record
                        continue
                    _, ident, payload = record
                    self.feed(ident, payload, self.clock())
        except Exception as exc:  # reported via .error; feedback simply goes stale
            self.error = repr(exc)

    def feed(self, ident, payload, now):
        """Decode one CAN frame (also used by tests / log replay)."""
        sample = pose_from_record(self.decoder.feed(ident, payload, now), now)
        if sample is not None:
            with self._lock:
                self._latest = sample

    def latest(self, now) -> Optional[PoseSample]:
        with self._lock:
            s = self._latest
        if s is None or now - s.received_s > STALE_S:
            return None
        return s

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(1.0)
        link = getattr(self, '_link', None)
        if link:
            try:
                link.write(b'stop\n')
                link.flush()
            finally:
                link.close()


def wrap_deg(a):
    return (a + 180.0) % 360.0 - 180.0


class YawSignCheck:
    """Confirms that +tangential rpm (CCW in the spin model) rotates the body CCW.

    Needs a commanded spin of >= MIN_RPM with the wheels actually running for
    HOLD_S and a measured rate of >= MIN_RATE in either direction.
    """
    MIN_RPM = 60.0
    MIN_RATE_DEGPS = 15.0
    HOLD_S = 0.3

    def __init__(self, verified_sign=None):
        self.sign = verified_sign      # +1/-1 once known, None while unknown
        self.failed = False
        self._agree_since = None
        self._disagree_since = None

    @property
    def confirmed(self):
        return self.sign is not None and not self.failed

    def update(self, now, applied_rpm, wheel_rpm_abs_min, pose: Optional[PoseSample]):
        """applied_rpm: tangential command (+CCW). wheel_rpm_abs_min: slowest |wheel| feedback."""
        if self.failed or pose is None or abs(applied_rpm) < self.MIN_RPM or wheel_rpm_abs_min < 0.5 * abs(applied_rpm):
            self._agree_since = self._disagree_since = None
            return
        if abs(pose.yaw_rate_degps) < self.MIN_RATE_DEGPS:
            return
        observed = 1 if applied_rpm * pose.yaw_rate_degps > 0 else -1
        expected = self.sign if self.sign is not None else observed
        if observed == expected:
            self._disagree_since = None
            self._agree_since = self._agree_since if self._agree_since is not None else now
            if self.sign is None and now - self._agree_since >= self.HOLD_S:
                self.sign = observed
        else:
            self._agree_since = None
            self._disagree_since = self._disagree_since if self._disagree_since is not None else now
            if now - self._disagree_since >= self.HOLD_S:
                self.failed = True


class HeadingHold:
    """PI on body yaw while travelling in parallel steer.

    Output is the tangential yaw rpm (+CCW) for rc_parallel_yaw_targets, which
    itself limits it to 20% of travel. Engages above MIN_TRAVEL_RPM, keeps the
    held yaw through brief stops (RELEASE_S), recaptures after spin.
    """
    KP = 3.0              # 1/s : 5deg error -> 0.26 rad/s
    KI = 1.0              # 1/s^2
    MAX_RATE = 0.8        # rad/s
    MIN_TRAVEL_RPM = 40.0
    RELEASE_S = 0.5
    DIVERGE_DEG = 25.0

    def __init__(self):
        self.target = None
        self.integral = 0.0
        self._idle_since = None
        self.disabled = False
        self.last = {}

    def reset(self):
        self.target = None
        self.integral = 0.0
        self._idle_since = None

    def update(self, now, dt, travel_rpm, pose: Optional[PoseSample], sign: Optional[int]):
        self.last = dict(active=False)
        if self.disabled or sign is None:
            self.reset()
            return 0.0
        if abs(travel_rpm) < self.MIN_TRAVEL_RPM:
            if self._idle_since is None:
                self._idle_since = now
            if now - self._idle_since >= self.RELEASE_S:
                self.reset()
            return 0.0
        self._idle_since = None
        if pose is None:
            # Keep the target (short dropout), stop correcting; no integration on stale data.
            return 0.0
        if self.target is None or self.target[1] != pose.generation:
            self.target = (pose.yaw_deg, pose.generation)
            self.integral = 0.0
        error = math.radians(wrap_deg(self.target[0] - pose.yaw_deg))
        if abs(math.degrees(error)) >= self.DIVERGE_DEG:
            self.disabled = True
            self.reset()
            self.last = dict(active=False, disabled='diverged')
            return 0.0
        rate = self.KP * error + self.KI * self.integral
        limit = min(self.MAX_RATE, 0.2 * abs(travel_rpm) / RPM_PER_RAD_S)
        if abs(rate) < limit:
            self.integral += error * dt     # conditional integration = anti-windup
        rate = max(-limit, min(limit, rate))
        self.last = dict(active=True, target_deg=round(self.target[0], 3), error_deg=round(math.degrees(error), 3),
                         rate_rad_s=round(rate, 4))
        return sign * rate * RPM_PER_RAD_S


class SpinRate:
    """PI on yaw rate for in-place spin; returns the corrected tangential rpm (+CCW)."""
    KP = 0.6              # rpm per rpm-equivalent of rate error
    KI = 3.0              # 1/s
    MAX_CORRECTION = 0.3  # fraction of |reference|
    MIN_RPM = 30.0

    def __init__(self):
        self.integral = 0.0
        self._dir = 0
        self.last = {}

    def update(self, dt, reference_rpm, wheel_rpm_abs_min, pose: Optional[PoseSample], sign: Optional[int]):
        self.last = dict(active=False)
        direction = (reference_rpm > 0) - (reference_rpm < 0)
        if direction != self._dir or abs(reference_rpm) < self.MIN_RPM:
            self.integral = 0.0
        self._dir = direction
        if sign is None or pose is None or abs(reference_rpm) < self.MIN_RPM:
            return reference_rpm
        # Posture not reached yet (bridge still holding wheels): no integration.
        if wheel_rpm_abs_min < 0.5 * abs(reference_rpm):
            return reference_rpm
        measured_rpm = sign * math.radians(pose.yaw_rate_degps) * RPM_PER_RAD_S
        error = reference_rpm - measured_rpm
        limit = self.MAX_CORRECTION * abs(reference_rpm)
        correction = self.KP * error + self.KI * self.integral
        if abs(correction) < limit:
            self.integral += error * dt
        correction = max(-limit, min(limit, correction))
        self.last = dict(active=True, measured_rpm=round(measured_rpm, 1), correction_rpm=round(correction, 1))
        return reference_rpm + correction
