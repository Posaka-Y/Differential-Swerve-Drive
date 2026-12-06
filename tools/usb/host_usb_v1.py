"""`host-usb/1` JSON Lines codec shared by the mini PC adapter and host tests.

Wire rules are aligned with the output-disabled `host-usb/1-monitor`
(`central_firmware/bringup/usb_monitor_main.cpp`, `tools/usb/teensy_monitor.py`):

* one UTF-8 JSON object per LF, at most 768 bytes before the LF;
* a partial line older than 100 ms is dropped with ``LINE_TIMEOUT`` and the
  receiver discards bytes until the next LF (resync);
* NUL, or any control byte other than JSON whitespace TAB/CR, is
  ``BAD_CHARACTER``; trailing SP/TAB/CR after the object (``\\r\\n``) is allowed;
* envelope ``{"v": 1, "type": "<lowercase>", "request": "<16 lowercase hex>"}``;
  an ``error`` whose request cannot be identified carries ``"request": null``;
* 64-bit ids/sequences are exactly 16 lowercase hex digits; ``source_boot`` and
  ``token`` are non-zero; NaN/Infinity and duplicate keys are rejected.

Only the message shapes are defined here.  Start/stop policy lives in the
central ``OperationController``; this module never decides motor power.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

PROTOCOL = "host-usb/1"
VERSION = 1
MAX_LINE_BYTES = 768
LINE_TIMEOUT_MS = 100
INPUT_TIMEOUT_MS = 150
INPUT_PERIOD_MS = 20  # 50 Hz
MAX_LINEAR_MPS = 1.5
MAX_OMEGA_RAD_S = 4.0
UINT32_MAX = 0xFFFFFFFF
UINT64_MAX = 0xFFFFFFFFFFFFFFFF

TYPES = ("hello", "source_open", "input", "stop", "state", "ack", "error")
REQUEST_TYPES = ("hello", "source_open", "input", "stop")
RESPONSE_TYPES = ("hello", "source_open", "state", "ack", "error")

ERROR_CODES = frozenset((
    "BAD_JSON", "TRAILING_DATA", "BAD_REQUEST", "BAD_VERSION", "BAD_TYPE",
    "UNKNOWN_TYPE", "UNKNOWN_FIELD", "BAD_FIELDS", "BAD_SOURCE", "STALE_SOURCE",
    "REPLAY", "BAD_AGE", "BAD_BOOL", "BAD_NUMBER", "OUT_OF_RANGE",
    "INCONSISTENT_INPUT", "INPUT_EXPIRED", "LINE_TOO_LONG", "LINE_TIMEOUT",
    "BAD_CHARACTER", "TOKEN_EXHAUSTED",
))
# Errors raised before the request id is known; these carry request=null.
FRAMING_ERRORS = frozenset(("BAD_JSON", "TRAILING_DATA", "BAD_REQUEST",
                            "LINE_TOO_LONG", "LINE_TIMEOUT", "BAD_CHARACTER"))

INPUT_BOOLS = ("connected", "r1", "options", "circle", "neutral")
INPUT_NUMBERS = ("vx_mps", "vy_mps", "omega_rad_s")
INPUT_FIELDS = ("v", "type", "request", "source_boot", "token", "seq", "age_ms") \
    + INPUT_BOOLS + INPUT_NUMBERS
BASIC_FIELDS = ("v", "type", "request")

OPERATION_STATES = ("off", "starting", "ready", "running", "stopping", "fault")
OPERATION_REASONS = ("none", "stop_requested", "input_lost", "source_changed",
                     "drive_lost", "sensor_lost", "estop", "configuration",
                     "start_timeout", "stop_timeout", "clock_invalid")

_ALLOWED_CONTROL = frozenset(b"\t\r")
_TRAILING_WS = frozenset(" \t\r")


class CodecError(Exception):
    """Protocol rejection with a fixed code and the request id (or None)."""

    def __init__(self, code: str, request: Optional[str] = None):
        if code not in ERROR_CODES:
            raise ValueError(f"unknown error code {code!r}")
        super().__init__(code)
        self.code = code
        self.request = request


class _NonFinite:
    """Placeholder for NaN/Infinity/overflowed numbers; always BAD_NUMBER."""

    def __repr__(self) -> str:
        return "<non-finite>"


_NON_FINITE = _NonFinite()


class _DuplicateKey(ValueError):
    pass


def _pairs_hook(pairs: List[Tuple[str, object]]) -> Dict[str, object]:
    out: Dict[str, object] = {}
    for key, value in pairs:
        if key in out:
            raise _DuplicateKey(key)
        out[key] = value
    return out


def _parse_float(text: str) -> object:
    value = float(text)
    return value if math.isfinite(value) else _NON_FINITE


_DECODER = json.JSONDecoder(object_pairs_hook=_pairs_hook,
                            parse_constant=lambda _name: _NON_FINITE,
                            parse_float=_parse_float)


# --------------------------------------------------------------------------
# Field helpers


def format_hex64(value: int) -> str:
    if type(value) is not int or not 0 <= value <= UINT64_MAX:
        raise ValueError("64-bit value out of range")
    return f"{value:016x}"


def parse_hex64(value: object, allow_zero: bool = False) -> Optional[int]:
    """Exactly 16 lowercase hex digits; zero is rejected unless allowed."""
    if type(value) is not str or len(value) != 16:
        return None
    if any(c not in "0123456789abcdef" for c in value):
        return None
    number = int(value, 16)
    if number == 0 and not allow_zero:
        return None
    return number


def is_strict_bool(value: object) -> bool:
    return type(value) is bool


def is_finite_number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def is_uint32(value: object) -> bool:
    return type(value) is int and 0 <= value <= UINT32_MAX


def _check_fields(obj: Dict[str, object], allowed, required=()) -> bool:
    return all(k in allowed for k in obj) and all(k in obj for k in required)


# --------------------------------------------------------------------------
# Framing


class LineFramer:
    """Byte-stream → line splitter equivalent to the monitor ``pollUsb``.

    ``feed`` returns a list of ``("line", bytes)`` and ``("error", code)``
    events in arrival order.  ``poll`` must be called with the current
    monotonic time to enforce the partial-line deadline even without bytes.
    """

    def __init__(self, max_line: int = MAX_LINE_BYTES,
                 timeout_ms: int = LINE_TIMEOUT_MS):
        self.max_line = max_line
        self.timeout_ms = timeout_ms
        self._line = bytearray()
        self._discard = False
        self._frame_at = 0

    def poll(self, now_ms: int) -> List[Tuple[str, object]]:
        if self._line and now_ms - self._frame_at >= self.timeout_ms:
            self._line.clear()
            self._discard = True
            return [("error", "LINE_TIMEOUT")]
        return []

    def feed(self, data: bytes, now_ms: int) -> List[Tuple[str, object]]:
        events = self.poll(now_ms)
        for c in data:
            if c == 0x0A:
                if not self._discard and self._line:
                    events.append(("line", bytes(self._line)))
                self._line.clear()
                self._discard = False
                continue
            if self._discard:
                continue
            if not self._line:
                self._frame_at = now_ms
            if c == 0 or len(self._line) == self.max_line:
                self._line.clear()
                self._discard = True
                events.append(("error", "BAD_CHARACTER" if c == 0 else "LINE_TOO_LONG"))
                continue
            self._line.append(c)
        return events


# --------------------------------------------------------------------------
# Decoding


def parse_object(line: bytes, allow_null_request: bool = False
                 ) -> Tuple[Dict[str, object], Optional[str]]:
    """Lexical layer: returns the object and its validated request id.

    Raises CodecError for BAD_CHARACTER/BAD_JSON/TRAILING_DATA/BAD_REQUEST,
    all with ``request=None`` because the request id is not yet trusted.
    ``allow_null_request`` accepts ``"request": null`` (central ``error`` only).
    A single terminating LF (as produced by ``encode_line``) is ignored.
    """
    if line.endswith(b"\n"):
        line = line[:-1]
    if len(line) > MAX_LINE_BYTES:
        raise CodecError("LINE_TOO_LONG")
    if any(c < 0x20 and c not in _ALLOWED_CONTROL for c in line):
        raise CodecError("BAD_CHARACTER")
    try:
        text = line.decode("utf-8")
    except UnicodeDecodeError:
        raise CodecError("BAD_JSON") from None
    start = 0
    while start < len(text) and text[start] in _TRAILING_WS:
        start += 1
    try:
        obj, end = _DECODER.raw_decode(text, start)
    except (ValueError, RecursionError):  # includes duplicate keys
        raise CodecError("BAD_JSON") from None
    if type(obj) is not dict:
        raise CodecError("BAD_JSON")
    if any(c not in _TRAILING_WS for c in text[end:]):
        raise CodecError("TRAILING_DATA")
    request = obj.get("request")
    if allow_null_request and "request" in obj and request is None:
        return obj, None
    if parse_hex64(request) is None:
        raise CodecError("BAD_REQUEST")
    return obj, request  # type: ignore[return-value]


def _check_envelope(obj: Dict[str, object], request: str) -> str:
    version = obj.get("v")
    if type(version) is not int or version != VERSION:
        raise CodecError("BAD_VERSION", request)
    kind = obj.get("type")
    if type(kind) is not str or "\x00" in kind:
        raise CodecError("BAD_TYPE", request)
    if kind not in TYPES:
        raise CodecError("UNKNOWN_TYPE", request)
    return kind


@dataclass(frozen=True)
class InputSample:
    request: str
    source_boot: int
    token: int
    seq: int
    age_ms: int
    connected: bool
    r1: bool
    options: bool
    circle: bool
    neutral: bool
    vx_mps: float
    vy_mps: float
    omega_rad_s: float


# Optional identity check called between BAD_FIELDS and BAD_AGE, matching
# the monitor's order (STALE_SOURCE/REPLAY before value typing).
IdentityCheck = Callable[[int, int, int, str], None]


def _decode_input(obj: Dict[str, object], request: str,
                  identity: Optional[IdentityCheck]) -> InputSample:
    if not _check_fields(obj, INPUT_FIELDS):
        raise CodecError("BAD_FIELDS", request)
    source = parse_hex64(obj.get("source_boot"))
    token = parse_hex64(obj.get("token"))
    seq = parse_hex64(obj.get("seq"))
    if source is None or token is None or seq is None:
        raise CodecError("BAD_FIELDS", request)
    if identity is not None:
        identity(source, token, seq, request)
    if not is_uint32(obj.get("age_ms")):
        raise CodecError("BAD_AGE", request)
    for key in INPUT_BOOLS:
        if not is_strict_bool(obj.get(key)):
            raise CodecError("BAD_BOOL", request)
    for key in INPUT_NUMBERS:
        if not is_finite_number(obj.get(key)):
            raise CodecError("BAD_NUMBER", request)
    vx, vy, w = (float(obj[k]) for k in INPUT_NUMBERS)  # type: ignore[arg-type]
    if abs(vx) > MAX_LINEAR_MPS or abs(vy) > MAX_LINEAR_MPS or abs(w) > MAX_OMEGA_RAD_S:
        raise CodecError("OUT_OF_RANGE", request)
    if (obj["neutral"] or not obj["r1"]) and (vx != 0 or vy != 0 or w != 0):
        raise CodecError("INCONSISTENT_INPUT", request)
    return InputSample(request, source, token, seq, obj["age_ms"],  # type: ignore[arg-type]
                       obj["connected"], obj["r1"], obj["options"],  # type: ignore[arg-type]
                       obj["circle"], obj["neutral"], vx, vy, w)  # type: ignore[arg-type]


def decode_request(line: bytes, identity: Optional[IdentityCheck] = None):
    """Decode a host→central line.

    Returns ``InputSample`` for ``input`` and a dict for hello/source_open/stop
    (``source_boot`` converted to int for source_open).
    """
    obj, request = parse_object(line)
    kind = _check_envelope(obj, request)
    if kind not in REQUEST_TYPES:
        raise CodecError("UNKNOWN_TYPE", request)
    if kind in ("hello", "stop"):
        if not _check_fields(obj, BASIC_FIELDS):
            raise CodecError("UNKNOWN_FIELD", request)
        return {"type": kind, "request": request}
    if kind == "source_open":
        source = parse_hex64(obj.get("source_boot"))
        if not _check_fields(obj, BASIC_FIELDS + ("source_boot",)) or source is None:
            raise CodecError("BAD_SOURCE", request)
        return {"type": kind, "request": request, "source_boot": source}
    return _decode_input(obj, request, identity)


def decode_response(line: bytes) -> Dict[str, object]:
    """Decode a central→host line into a dict with typed 64-bit fields.

    ``error`` may carry ``request: null``; all other responses need an id.
    """
    obj, request = parse_object(line, allow_null_request=True)
    kind = _check_envelope(obj, request)  # type: ignore[arg-type]
    if request is None and kind != "error":
        raise CodecError("BAD_REQUEST")
    if kind not in RESPONSE_TYPES:
        raise CodecError("UNKNOWN_TYPE", request)
    out: Dict[str, object] = {"type": kind, "request": request}
    if kind in ("ack", "error"):
        if not _check_fields(obj, BASIC_FIELDS + ("code",), BASIC_FIELDS + ("code",)):
            raise CodecError("UNKNOWN_FIELD", request)
        code = obj["code"]
        if type(code) is not str or (kind == "error" and code not in ERROR_CODES):
            raise CodecError("BAD_FIELDS", request)
        out["code"] = code
    elif kind == "hello":
        fields = BASIC_FIELDS + ("protocol", "central_boot", "max_line_bytes",
                                 "input_timeout_ms")
        if not _check_fields(obj, fields, fields):
            raise CodecError("UNKNOWN_FIELD", request)
        boot = parse_hex64(obj["central_boot"])
        if (obj["protocol"] != PROTOCOL or boot is None or
                obj["max_line_bytes"] != MAX_LINE_BYTES or
                obj["input_timeout_ms"] != INPUT_TIMEOUT_MS or
                not is_uint32(obj["max_line_bytes"]) or
                not is_uint32(obj["input_timeout_ms"])):
            raise CodecError("BAD_FIELDS", request)
        out.update(protocol=PROTOCOL, central_boot=boot,
                   max_line_bytes=MAX_LINE_BYTES, input_timeout_ms=INPUT_TIMEOUT_MS)
    elif kind == "source_open":
        fields = BASIC_FIELDS + ("source_boot", "token")
        if not _check_fields(obj, fields, fields):
            raise CodecError("UNKNOWN_FIELD", request)
        source = parse_hex64(obj["source_boot"])
        token = parse_hex64(obj["token"])
        if source is None or token is None:
            raise CodecError("BAD_SOURCE", request)
        out.update(source_boot=source, token=token)
    else:  # state
        fields = BASIC_FIELDS + ("state", "reason", "central_boot", "epoch",
                                 "source_boot", "token", "input_fresh",
                                 "motor_power_enable", "output_permitted")
        if not _check_fields(obj, fields, fields):
            raise CodecError("UNKNOWN_FIELD", request)
        if obj["state"] not in OPERATION_STATES or obj["reason"] not in OPERATION_REASONS:
            raise CodecError("BAD_FIELDS", request)
        boot = parse_hex64(obj["central_boot"])
        epoch = parse_hex64(obj["epoch"], allow_zero=True)
        # No bound source is reported as null, never as a zero id.
        source = None if obj["source_boot"] is None else parse_hex64(obj["source_boot"])
        token = None if obj["token"] is None else parse_hex64(obj["token"])
        if (boot is None or epoch is None or
                (obj["source_boot"] is not None and source is None) or
                (obj["token"] is not None and token is None) or
                (source is None) != (token is None)):
            raise CodecError("BAD_FIELDS", request)
        for key in ("input_fresh", "motor_power_enable", "output_permitted"):
            if not is_strict_bool(obj[key]):
                raise CodecError("BAD_BOOL", request)
        out.update(state=obj["state"], reason=obj["reason"], central_boot=boot,
                   epoch=epoch, source_boot=source, token=token,
                   input_fresh=obj["input_fresh"],
                   motor_power_enable=obj["motor_power_enable"],
                   output_permitted=obj["output_permitted"])
    return out


# --------------------------------------------------------------------------
# Encoding


def encode_line(message: Dict[str, object]) -> bytes:
    data = json.dumps(message, separators=(",", ":"), allow_nan=False,
                      ensure_ascii=True).encode("ascii")
    if len(data) > MAX_LINE_BYTES:
        raise ValueError("encoded line exceeds host-usb/1 limit")
    return data + b"\n"


def _envelope(kind: str, request: Optional[int]) -> Dict[str, object]:
    if kind not in TYPES:
        raise ValueError(kind)
    if request is None:
        if kind != "error":
            raise ValueError("only error may omit the request id")
        return {"v": VERSION, "type": kind, "request": None}
    if request == 0:
        raise ValueError("request id must be non-zero")
    return {"v": VERSION, "type": kind, "request": format_hex64(request)}


def encode_hello(request: int) -> bytes:
    return encode_line(_envelope("hello", request))


def encode_source_open(request: int, source_boot: int) -> bytes:
    if not source_boot:
        raise ValueError("source_boot must be non-zero")
    msg = _envelope("source_open", request)
    msg["source_boot"] = format_hex64(source_boot)
    return encode_line(msg)


def encode_stop(request: int) -> bytes:
    return encode_line(_envelope("stop", request))


def input_message(request: int, source_boot: int, token: int, seq: int,
                  age_ms: int, connected: bool, r1: bool, options: bool,
                  circle: bool, neutral: bool, vx_mps: float, vy_mps: float,
                  omega_rad_s: float) -> Dict[str, object]:
    if not source_boot or not token or not seq:
        raise ValueError("source_boot/token/seq must be non-zero")
    if not is_uint32(age_ms):
        raise ValueError("age_ms must be uint32")
    msg = _envelope("input", request)
    msg.update(source_boot=format_hex64(source_boot), token=format_hex64(token),
               seq=format_hex64(seq), age_ms=age_ms, connected=bool(connected),
               r1=bool(r1), options=bool(options), circle=bool(circle),
               neutral=bool(neutral), vx_mps=float(vx_mps), vy_mps=float(vy_mps),
               omega_rad_s=float(omega_rad_s))
    return msg


def encode_input(*args, **kwargs) -> bytes:
    return encode_line(input_message(*args, **kwargs))


def encode_hello_reply(request: int, central_boot: int) -> bytes:
    msg = _envelope("hello", request)
    msg.update(protocol=PROTOCOL, central_boot=format_hex64(central_boot),
               max_line_bytes=MAX_LINE_BYTES, input_timeout_ms=INPUT_TIMEOUT_MS)
    return encode_line(msg)


def encode_source_open_reply(request: int, source_boot: int, token: int) -> bytes:
    msg = _envelope("source_open", request)
    msg.update(source_boot=format_hex64(source_boot), token=format_hex64(token))
    return encode_line(msg)


def encode_ack(request: int, code: str) -> bytes:
    msg = _envelope("ack", request)
    msg["code"] = code
    return encode_line(msg)


def encode_error(request: Optional[int], code: str) -> bytes:
    if code not in ERROR_CODES:
        raise ValueError(code)
    msg = _envelope("error", request)
    msg["code"] = code
    return encode_line(msg)


def encode_state(request: int, state: str, reason: str, central_boot: int,
                 epoch: int, source_boot: Optional[int], token: Optional[int],
                 input_fresh: bool, motor_power_enable: bool,
                 output_permitted: bool) -> bytes:
    if state not in OPERATION_STATES or reason not in OPERATION_REASONS:
        raise ValueError("unknown state/reason")
    msg = _envelope("state", request)
    msg.update(state=state, reason=reason, central_boot=format_hex64(central_boot),
               epoch=format_hex64(epoch),
               source_boot=None if source_boot is None else format_hex64(source_boot),
               token=None if token is None else format_hex64(token),
               input_fresh=bool(input_fresh),
               motor_power_enable=bool(motor_power_enable),
               output_permitted=bool(output_permitted))
    return encode_line(msg)


# --------------------------------------------------------------------------
# Reference receiver (central side) used by host tests / SIL.


class SourceSession:
    """Central-side source/token/sequence gate, mirroring ``input_probe``.

    Tokens strictly increase across opens.  An expired or disconnected input
    closes the session; only a new ``source_open`` reopens it.  Power-on is
    *not* decided here (OperationController requires a fresh Options press).
    """

    def __init__(self, input_timeout_ms: int = INPUT_TIMEOUT_MS):
        self.input_timeout_ms = input_timeout_ms
        self.source_boot = 0
        self.token = 0
        self.sequence = 0
        self.open = False
        self.seen = False
        self.sample_at = 0

    def open_source(self, source_boot: int, request: Optional[str] = None) -> int:
        if self.token == UINT64_MAX:
            raise CodecError("TOKEN_EXHAUSTED", request)
        self.token += 1
        self.source_boot = source_boot
        self.sequence = 0
        self.open = True
        self.seen = False
        return self.token

    def poll(self, now_ms: int) -> None:
        if self.open and self.seen and now_ms - self.sample_at >= self.input_timeout_ms:
            self.open = False

    def fresh(self, now_ms: int) -> bool:
        self.poll(now_ms)
        return self.open and self.seen

    def check_identity(self, source: int, token: int, seq: int, request: str) -> None:
        if not self.open or source != self.source_boot or token != self.token:
            raise CodecError("STALE_SOURCE", request)
        if seq <= self.sequence:
            raise CodecError("REPLAY", request)

    def accept(self, sample: InputSample, now_ms: int) -> None:
        if sample.age_ms >= self.input_timeout_ms or not sample.connected:
            self.open = False
            raise CodecError("INPUT_EXPIRED", sample.request)
        self.sequence = sample.seq
        self.sample_at = now_ms - sample.age_ms
        self.seen = True

    def close(self) -> None:
        self.open = False


class ReferenceReceiver:
    """Framing + decode + session; returns encoded response lines.

    Accepted ``input`` is not ACKed (50 Hz ``state`` carries ``input_fresh``).
    """

    def __init__(self, central_boot: int):
        self.central_boot = central_boot
        self.framer = LineFramer()
        self.session = SourceSession()
        self.accepted: List[InputSample] = []
        self.stop_requests = 0

    def feed(self, data: bytes, now_ms: int) -> List[bytes]:
        self.session.poll(now_ms)
        out: List[bytes] = []
        for kind, value in self.framer.feed(data, now_ms):
            if kind == "error":
                out.append(encode_error(None, value))  # type: ignore[arg-type]
            else:
                reply = self.handle_line(value, now_ms)  # type: ignore[arg-type]
                if reply is not None:
                    out.append(reply)
        return out

    def poll(self, now_ms: int) -> List[bytes]:
        self.session.poll(now_ms)
        return [encode_error(None, code) for _k, code in self.framer.poll(now_ms)]  # type: ignore[arg-type]

    def handle_line(self, line: bytes, now_ms: int) -> Optional[bytes]:
        try:
            msg = decode_request(line, self.session.check_identity)
            if isinstance(msg, InputSample):
                self.session.accept(msg, now_ms)
                self.accepted.append(msg)
                return None
            request = int(msg["request"], 16)  # type: ignore[arg-type]
            if msg["type"] == "hello":
                return encode_hello_reply(request, self.central_boot)
            if msg["type"] == "source_open":
                token = self.session.open_source(msg["source_boot"], msg["request"])  # type: ignore[arg-type]
                return encode_source_open_reply(request, msg["source_boot"], token)  # type: ignore[arg-type]
            self.session.close()
            self.stop_requests += 1
            return encode_ack(request, "STOP_ACCEPTED")
        except CodecError as exc:
            return encode_error(None if exc.request is None else int(exc.request, 16),
                                exc.code)
