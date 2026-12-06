"""ODOM (F405 gyro-fused pose) feedback for the manual RC runner.

Source: F405 ODOM_STATE 0x304 (sensor-v2, config>=3: yaw from bias-corrected
gyro, translation from the measuring wheels). It reaches the mini PC through
the Central V2 USB monitor (`odom-bin` stream). This module never sends
actuator commands and never grants permission: on stale/invalid/changed-boot
data it returns no correction and the runner falls back to the open-loop
behaviour it had before.

The control law (heading hold, spin-rate PI, yaw sign self-check) is the
shared C++ core central_firmware/src/control/yaw_feedback.cpp, the same code
the central MCU will run; YawFeedback here is only its ctypes wrapper. This
file owns transport/decoding only.
"""
import ctypes as ct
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

POSE_ID = 0x304
XY_VALID = 0x03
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
    x_mm: float
    y_mm: float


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
                      received_s, v['flags'], v['validity'], v['x_mm'], v['y_mm'])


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
        self.on_record = None   # optional callback(decoded record dict), runs on the reader thread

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
        record = self.decoder.feed(ident, payload, now)
        if record is not None and self.on_record is not None:
            self.on_record(dict(record, received_monotonic_s=now))
        sample = pose_from_record(record, now)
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


LIB_PATH = Path(__file__).resolve().parents[2] / 'central_firmware/build/canable-rc/libcanable_rc_bridge.so'


def load_lib(path=LIB_PATH):
    lib = ct.CDLL(str(path))
    lib.rc_yaw_create.argtypes = [ct.c_int]; lib.rc_yaw_create.restype = ct.c_void_p
    lib.rc_yaw_use_low_speed_spin_profile.argtypes = [ct.c_void_p]
    lib.rc_yaw_use_low_speed_spin_profile.restype = None
    lib.rc_yaw_use_low_speed_hold_profile.argtypes = [ct.c_void_p]
    lib.rc_yaw_use_low_speed_hold_profile.restype = None
    lib.rc_yaw_destroy.argtypes = [ct.c_void_p]
    lib.rc_yaw_set_hold.argtypes = [ct.c_void_p, ct.c_float, ct.c_float, ct.c_float, ct.c_float]
    lib.rc_yaw_set_hold.restype = ct.c_int
    lib.rc_yaw_set_hold_ext.argtypes = [ct.c_void_p, ct.c_float, ct.c_float, ct.c_float]
    lib.rc_yaw_set_hold_ext.restype = ct.c_int
    lib.rc_yaw_hold_ff_ratio.argtypes = [ct.c_void_p]
    lib.rc_yaw_hold_ff_ratio.restype = ct.c_float
    lib.rc_yaw_rpm_per_rad_s.argtypes = [ct.c_void_p]; lib.rc_yaw_rpm_per_rad_s.restype = ct.c_float
    lib.rc_yaw_status.argtypes = [ct.c_void_p, ct.POINTER(ct.c_int32)]
    lib.rc_yaw_sign_update.argtypes = [ct.c_void_p, ct.c_uint32, ct.c_float, ct.c_float, ct.c_uint32, ct.c_float]
    lib.rc_yaw_hold_release.argtypes = [ct.c_void_p]
    lib.rc_yaw_hold.argtypes = [ct.c_void_p, ct.c_uint32, ct.c_float, ct.c_float, ct.c_uint32, ct.c_float, ct.c_float,
                                ct.c_uint64, ct.c_uint32, ct.c_uint32, ct.POINTER(ct.c_float)]
    lib.rc_yaw_hold.restype = ct.c_float
    lib.rc_yaw_hold_target.argtypes = [*lib.rc_yaw_hold.argtypes, ct.c_float]
    lib.rc_yaw_hold_target.restype = ct.c_float
    lib.rc_yaw_spin.argtypes = [ct.c_void_p, ct.c_float, ct.c_float, ct.c_float, ct.c_uint32, ct.c_float, ct.POINTER(ct.c_float)]
    lib.rc_yaw_spin.restype = ct.c_float
    return lib


def _ms(now_s):
    return int(round(now_s * 1000)) & 0xFFFFFFFF


class YawFeedback:
    """ctypes wrapper of the shared core (one context per run).

    Model rpm = tangential wheel speed of the spin model (+CCW under the radial
    posture model). The loops stay off until the yaw sign is confirmed by the
    first real spin (or verified_sign is given); a contradiction or a heading
    divergence latches them off for the session.
    """

    def __init__(self, verified_sign=None, lib=None, *, low_speed_spin=False, low_speed_hold=False):
        self.lib = lib or load_lib()
        self.ctx = self.lib.rc_yaw_create(int(verified_sign or 0))
        if low_speed_spin:
            self.lib.rc_yaw_use_low_speed_spin_profile(self.ctx)
        if low_speed_hold:
            self.lib.rc_yaw_use_low_speed_hold_profile(self.ctx)
        self.rpm_per_rad_s = self.lib.rc_yaw_rpm_per_rad_s(self.ctx)
        self.hold_last = {}
        self.spin_last = {}

    def set_hold(self, kp, ki, max_ratio, output_tau_s):
        """Retune heading hold (only while stationary). Raises on values outside the core envelope."""
        if not self.lib.rc_yaw_set_hold(self.ctx, kp, ki, max_ratio, output_tau_s):
            raise ValueError(f'heading hold gains rejected: kp={kp} ki={ki} max_ratio={max_ratio} tau={output_tau_s}')

    def set_hold_ext(self, rate_kr, ff_learn_per_s, ff_init=None):
        """Inner yaw-rate loop gain and learned-feedforward rate; ff_init None keeps the learned ratio."""
        if not self.lib.rc_yaw_set_hold_ext(self.ctx, rate_kr, ff_learn_per_s, float('nan') if ff_init is None else ff_init):
            raise ValueError(f'heading hold extension rejected: rate_kr={rate_kr} ff_learn={ff_learn_per_s} ff_init={ff_init}')

    @property
    def ff_ratio(self):
        return self.lib.rc_yaw_hold_ff_ratio(self.ctx)

    def close(self):
        if self.ctx:
            self.lib.rc_yaw_destroy(self.ctx)
            self.ctx = None

    def status(self):
        s = (ct.c_int32 * 4)()
        self.lib.rc_yaw_status(self.ctx, s)
        return dict(sign=s[0] or None, sign_failed=bool(s[1]), hold_disabled=bool(s[2]), effective_sign=s[3] or None)

    def sign_update(self, now_s, applied_rpm, slowest_rpm, pose: Optional[PoseSample]):
        self.lib.rc_yaw_sign_update(self.ctx, _ms(now_s), applied_rpm, slowest_rpm, pose is not None,
                                    pose.yaw_rate_degps if pose else 0.0)

    def hold_release(self):
        self.lib.rc_yaw_hold_release(self.ctx)

    def hold(self, now_s, dt, travel_rpm, pose: Optional[PoseSample], *, target_deg=None):
        d = (ct.c_float * 4)()
        g = pose.generation if pose else (0, 0, 0)
        args = (self.ctx, _ms(now_s), dt, travel_rpm, pose is not None,
                pose.yaw_deg if pose else 0.0, pose.yaw_rate_degps if pose else 0.0,
                g[0], g[1], g[2], d)
        out = (self.lib.rc_yaw_hold(*args) if target_deg is None else
               self.lib.rc_yaw_hold_target(*args, target_deg))
        self.hold_last = dict(active=bool(d[0]), target_deg=None if math.isnan(d[1]) else round(d[1], 3),
                              error_deg=round(d[2], 3), rate_rad_s=round(d[3], 4),
                              ff_ratio=round(self.lib.rc_yaw_hold_ff_ratio(self.ctx), 4))
        return out

    def spin(self, dt, reference_rpm, slowest_rpm, pose: Optional[PoseSample]):
        d = (ct.c_float * 3)()
        out = self.lib.rc_yaw_spin(self.ctx, dt, reference_rpm, slowest_rpm, pose is not None,
                                   pose.yaw_rate_degps if pose else 0.0, d)
        self.spin_last = dict(active=bool(d[0]), measured_rpm=round(d[1], 1), correction_rpm=round(d[2], 1))
        return out
