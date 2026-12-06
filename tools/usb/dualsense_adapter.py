"""DualSense → `host-usb/1` operator adapter (mini PC side, hardware-free core).

The device and the clock are injected, so the same core runs against evdev on
the mini PC and against fakes in host tests.  The adapter only *reports* the
pad; the central ``OperationController`` decides start/stop and power.

Rules (docs/communication/MINIPC_USB_CONTROL_V1.md):

* ``input`` at 50 Hz while a device is connected, even without stick motion:
  each message needs a *new* device confirmation (``captured_ms`` advancing),
  gets a strictly increasing ``seq`` and the measured ``age_ms``.  A stalled
  cache is never resent with a fresh seq/age.
* ``neutral`` is evaluated after deadband and before R1/speed scaling, so
  releasing R1 cannot fake a neutral stick.
* On disconnect one ``connected=false`` input is sent immediately, then nothing
  until the device returns.
* A new ``source_open`` is requested after a device reconnect, after a ``state``
  for our own token reports ``input_fresh == false`` once it had been fresh,
  and after ``STALE_SOURCE``/``INPUT_EXPIRED``.  Binding never powers on: the
  operator must press Options again (central policy).
"""
from __future__ import annotations

import math
import secrets
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Protocol

import host_usb_v1 as usb


@dataclass(frozen=True)
class PadSample:
    """One confirmed reading of the pad.

    Axes are normalised to [-1, 1]: ``left_x`` +right, ``left_y`` +forward
    (stick pushed away), ``right_x`` +right.  ``captured_ms`` is the adapter
    clock time at which the device state was confirmed current.
    """
    captured_ms: int
    left_x: float = 0.0
    left_y: float = 0.0
    right_x: float = 0.0
    r1: bool = False
    options: bool = False
    circle: bool = False


class PadDevice(Protocol):
    def read(self) -> Optional[PadSample]:
        """Latest confirmed sample, or None while disconnected."""


@dataclass(frozen=True)
class AdapterConfig:
    deadband: float = 0.08
    max_vx_mps: float = 1.0
    max_vy_mps: float = 1.0
    max_omega_rad_s: float = 2.0
    period_ms: int = usb.INPUT_PERIOD_MS
    open_retry_ms: int = 500

    def validate(self) -> None:
        if not 0.0 <= self.deadband < 1.0:
            raise ValueError("deadband must be in [0, 1)")
        if not (0 < self.max_vx_mps <= usb.MAX_LINEAR_MPS and
                0 < self.max_vy_mps <= usb.MAX_LINEAR_MPS and
                0 < self.max_omega_rad_s <= usb.MAX_OMEGA_RAD_S):
            raise ValueError("speed scale exceeds host-usb/1 limits")
        if self.period_ms <= 0 or self.open_retry_ms <= 0:
            raise ValueError("periods must be positive")


def apply_deadband(value: float, deadband: float) -> float:
    if not math.isfinite(value):
        return 0.0
    value = max(-1.0, min(1.0, value))
    if abs(value) <= deadband:
        return 0.0
    return math.copysign((abs(value) - deadband) / (1.0 - deadband), value)


@dataclass(frozen=True)
class Command:
    neutral: bool
    vx_mps: float
    vy_mps: float
    omega_rad_s: float


def shape_command(sample: PadSample, config: AdapterConfig) -> Command:
    """Deadband → neutral decision → R1 gate → speed scale (body frame)."""
    lx = apply_deadband(sample.left_x, config.deadband)
    ly = apply_deadband(sample.left_y, config.deadband)
    rx = apply_deadband(sample.right_x, config.deadband)
    neutral = lx == 0.0 and ly == 0.0 and rx == 0.0
    if neutral or not sample.r1:
        return Command(neutral, 0.0, 0.0, 0.0)
    # +X forward, +Y left, CCW positive.  `+ 0.0` normalises -0.0.
    return Command(False, ly * config.max_vx_mps + 0.0,
                   -lx * config.max_vy_mps + 0.0,
                   -rx * config.max_omega_rad_s + 0.0)


class DualSenseAdapter:
    def __init__(self, device: PadDevice, clock: Callable[[], int],
                 config: AdapterConfig = AdapterConfig(),
                 source_boot: Optional[int] = None):
        config.validate()
        self.device = device
        self.clock = clock
        self.config = config
        self.source_boot = source_boot if source_boot else (secrets.randbits(64) or 1)
        self.token: Optional[int] = None
        self.request = 0
        self.seq = 0
        self.next_due: Optional[int] = None
        self.last_captured: Optional[int] = None
        self.connected = False
        self.need_open = True
        self.open_request: Optional[str] = None
        self.open_sent_at = 0
        self.fresh_seen = False
        self.token_first_request = 0
        self.reopen_count = 0

    # -- outgoing ---------------------------------------------------------

    def _next_request(self) -> int:
        if self.request >= usb.UINT64_MAX:
            raise RuntimeError("request id exhausted")
        self.request += 1
        return self.request

    def _source_open(self, now: int) -> bytes:
        request = self._next_request()
        self.open_request = usb.format_hex64(request)
        self.open_sent_at = now
        return usb.encode_source_open(request, self.source_boot)

    def _input(self, now: int, sample: Optional[PadSample]) -> bytes:
        assert self.token is not None
        self.seq += 1
        if sample is None:  # disconnect notice: observation made now
            return usb.encode_input(self._next_request(), self.source_boot, self.token,
                                    self.seq, 0, False, False, False, False, True,
                                    0.0, 0.0, 0.0)
        cmd = shape_command(sample, self.config)
        age = max(0, now - sample.captured_ms)
        return usb.encode_input(self._next_request(), self.source_boot, self.token,
                                self.seq, min(age, usb.UINT32_MAX), True, sample.r1,
                                sample.options, sample.circle, cmd.neutral,
                                cmd.vx_mps, cmd.vy_mps, cmd.omega_rad_s)

    def _invalidate_token(self) -> None:
        self.token = None
        self.need_open = True
        self.fresh_seen = False

    def step(self) -> List[bytes]:
        """Call frequently (>= 50 Hz); returns encoded lines to send."""
        now = self.clock()
        out: List[bytes] = []
        sample = self.device.read()
        if sample is None:
            if self.connected:
                self.connected = False
                if self.token is not None:
                    out.append(self._input(now, None))
                # A returning device must open a new source.
                self._invalidate_token()
                self.open_request = None
            return out
        if not self.connected:
            self.connected = True
            self._invalidate_token()
            self.open_request = None
            self.next_due = None
        if self.need_open and (self.open_request is None or
                               now - self.open_sent_at >= self.config.open_retry_ms):
            out.append(self._source_open(now))
            return out
        if self.token is None:
            return out
        if self.next_due is not None and now - self.next_due < 0:
            return out
        if self.last_captured is not None and sample.captured_ms <= self.last_captured:
            return out  # no new confirmation: never resend a cache
        self.last_captured = sample.captured_ms
        if self.next_due is None or now - self.next_due >= self.config.period_ms:
            self.next_due = now + self.config.period_ms  # resync after a stall
        else:
            self.next_due += self.config.period_ms
        out.append(self._input(now, sample))
        return out

    def stop_line(self) -> bytes:
        return usb.encode_stop(self._next_request())

    # -- incoming ---------------------------------------------------------

    def handle_line(self, line: bytes) -> Dict[str, object]:
        msg = usb.decode_response(line)
        kind = msg["type"]
        if kind == "source_open" and msg["request"] == self.open_request:
            if msg["source_boot"] == self.source_boot and self.connected:
                self.token = msg["token"]  # type: ignore[assignment]
                self.need_open = False
                self.fresh_seen = False
                self.seq = 0
                self.next_due = None
                self.token_first_request = self.request + 1
                self.reopen_count += 1
            self.open_request = None
        elif kind == "state" and self.token is not None and msg["token"] == self.token \
                and msg["source_boot"] == self.source_boot:
            if msg["input_fresh"]:
                self.fresh_seen = True
            elif self.fresh_seen:
                self._invalidate_token()
        elif kind == "error" and msg["code"] in ("STALE_SOURCE", "INPUT_EXPIRED") \
                and self.token is not None and msg["request"] is not None \
                and int(msg["request"], 16) >= self.token_first_request:  # type: ignore[arg-type]
            # Errors for inputs sent under an older token are ignored.
            self._invalidate_token()
        # TOKEN_EXHAUSTED keeps open_request pending; retried after open_retry_ms.
        return msg
