"""One-shot Z probe host state machine. No device opening, flashing or power control."""
from contextlib import nullcontext
import struct
import time

from drive_can_update import REQUEST
from upper_can_update import token
from upper_servo import wait_press

TAG = 0xfe1d2876
IDLE, READY, ARMED, ACTIVE, DONE, ABORTED, REJECTED, STOP_UNKNOWN = range(8)


def _send(tool, op, nonce, arg=0):
    if op not in (b"ZKTR", b"ZSEG", b"ZOBS", b"ZPRE", b"ZARM", b"ZGO!", b"ZKEY", b"ZOFF"):
        raise ValueError("unexpected Z operation")
    if op != b"ZOFF":
        tool.guard.check()
    tool.bus.send(REQUEST.pack(op, nonce, arg, tool.uid + b"ZP01", b"UPD1"))


def _ask(tool, op, nonce, arg=0):
    deadline = time.monotonic() + .25
    _send(tool, op, nonce, arg)
    header = struct.pack("<4sI4s", b"UMN1", nonce, op)
    while time.monotonic() < deadline:
        packet = tool.receive()
        if packet and len(packet) == 32 and packet[:12] == header:
            if time.monotonic() < deadline:
                return struct.unpack_from("<5I", packet, 12)
    raise TimeoutError(f"no timely {op!r} response")


def read_mapping(tool):
    """Read the disabled drive once. This consumes the probe boot."""
    tool.guard.wait_ready()
    tool.identify(TAG)
    if _ask(tool, b"ZOBS", token()) != (IDLE, 0, 0, 0, 0):
        raise RuntimeError("requires unused probe boot")
    words = _ask(tool, b"ZKTR", token())
    if not any(words):
        raise RuntimeError("Z mapping read failed")
    values = struct.unpack("<5f", struct.pack("<5I", *words))
    return dict(zip(("kt", "gr", "pmax", "vmax", "tmax"), values))


def run_once(tool, pad, *, shared_power=None, trial_timeout=False, torque_steps=False, lift_10mm=False, speed_sweep=False):
    """Injected transport and local input. No implicit retry on any exit."""
    if speed_sweep:
        lift_10mm = True
    if lift_10mm and (torque_steps or shared_power is None or not trial_timeout):
        raise ValueError("10 mm lift requires supervised power and trial timeout")
    tool.guard.wait_ready()
    tool.identify(TAG)
    if _ask(tool, b"ZOBS", token()) != (IDLE, 0, 0, 0, 0):
        raise RuntimeError("requires unused probe boot")
    if shared_power is not None:
        pad.previous = time.monotonic()
        wait_press(tool.guard, pad)
    power_window = shared_power if shared_power is not None else nullcontext()
    with power_window:
        return _run_powered(tool, pad, wait_for_options=shared_power is None,
                            trial_timeout=trial_timeout, torque_steps=torque_steps, lift_10mm=lift_10mm, speed_sweep=speed_sweep)


def _run_powered(tool, pad, *, wait_for_options, trial_timeout, torque_steps, lift_10mm, speed_sweep):
    session = token()
    try:
        state, reason, mode, timeout, replies = _ask(tool, b"ZPRE", token(), int(trial_timeout))
        if (state, reason, mode) != (READY, 0, 1) or not 120 <= timeout <= 2000:
            raise RuntimeError(
                f"Z preparation rejected: state={state}, reason={reason}, mode={mode}, "
                f"timeout_ticks={timeout}, replies={replies}"
            )
        if wait_for_options:
            pad.previous = time.monotonic()
            wait_press(tool.guard, pad)
        if lift_10mm and timeout != 500:
            raise RuntimeError("unexpected Z timeout")
        profile = 2 if torque_steps else 1
        if lift_10mm:
            profile = 4 if speed_sweep else 3
        key, state, reason, echo, _ = _ask(tool, b"ZARM", session, profile)
        if echo != profile:
            raise RuntimeError("unexpected Z trial profile")
        if state != ARMED or reason or not key or not pad.sample()[0]:
            raise RuntimeError("arm or input rejected")
        start = time.monotonic()
        _send(tool, b"ZGO!", session, key)
        sent, seq = start, 0
        duration = 5.30 if lift_10mm else 2.72 if torque_steps else .54
        while True:
            tool.guard.check()
            if not pad.sample()[0]:
                raise RuntimeError("operator input changed")
            now = time.monotonic()
            if now-sent >= .060:
                raise TimeoutError("late host heartbeat")
            if now-start >= duration:
                break
            if now-sent >= .025:
                seq += 1
                _send(tool, b"ZKEY", key, seq)
                sent = now
            time.sleep(.004)
    finally:
        _send(tool, b"ZOFF", session)
    result = _ask(tool, b"ZOBS", token())
    state, reason, count, accepted, flags = result
    count_ok = 18 <= count <= 640 if torque_steps else count == 120
    if lift_10mm:
        count_ok = 30 <= count <= 1250
    if (state != DONE or reason or not count_ok or not 0 < accepted <= seq
            or not flags & 1 or not 1 <= (flags >> 8 & 255) <= 4 or flags >> 16):
        raise RuntimeError(f"completion or disable unconfirmed: {result}")
    return result


def sweep_results(tool):
    """Read after power-off. An empty stage was never reached."""
    results = []
    for index, speed in enumerate((4.0, 5.0, 4.5)):
        echo, count, peak, torque, last = _ask(tool, b"ZSEG", token(), index)
        if echo != index or last > 2 or count > 1250 or (index > last and count):
            raise RuntimeError("invalid lift sweep summary")
        results.append(dict(stage=index, speed_mm_s=speed, samples=count,
                            peak_rad_s=peak/1000 if count else None,
                            peak_nm=torque/1000 if count else None))
    return results
