"""Read-only wheel and chassis telemetry from recorded JSONL or the output-disabled Teensy monitor."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
from pathlib import Path
import re
import secrets
import ssl
import sys
import threading
import time


# The USB monitor expires both wheel streams and the F405 pose stream at 100 ms.
FRESH_MS = 100
WHEEL_FIELDS = ("steer_rad", "wheel_rad_s")
CHASSIS_FIELDS = ("vx_mps", "vy_mps", "omega_rad_s")
MAX_LINE = 8192
BOOT = re.compile("[0-9a-f]{16}")


def number(value):
    return type(value) in (int, float) and abs(value) <= sys.float_info.max


class State:
    def __init__(self, mode, source, clock=time.monotonic):
        self.mode = mode
        self.source = source
        self.clock = clock
        self.lock = threading.Lock()
        self.samples = {}
        self.error = False

    def clear(self, error=False):
        with self.lock:
            self.samples.clear()
            self.error = error

    def accept(self, message):
        if type(message) is not dict:
            raise ValueError("Expected a monitor JSON object")
        kind = message.get("type")
        if "motor_en" in message or kind in {"hello", "drive_state", "central_state"}:
            if type(message.get("motor_en")) is not int or message["motor_en"] != 0:
                raise ValueError("Output-disabled state unconfirmed")
        if message.get("output_permitted", False) is not False:
            raise ValueError("Unexpected output permission")
        if kind == "central_state" and (message.get("output_permitted") is not False
                or message.get("state") != "OUTPUT_DISABLED" or type(message.get("selftest")) is not int
                or message["selftest"] != 0):
            raise ValueError("Invalid central monitor state")
        if kind not in {"drive_state", "odom_state"}:
            return
        unit = message.get("unit_id")
        allowed_units = (4,) if kind == "odom_state" else (1, 2, 3)
        if type(unit) is not int or unit not in allowed_units:
            raise ValueError(f"Invalid unit for {kind}")
        fields = CHASSIS_FIELDS if unit == 4 else WHEEL_FIELDS
        boot, seq, age = (message.get(k) for k in ("boot", "sequence", "age_ms"))
        seen = (isinstance(boot, str) and BOOT.fullmatch(boot) and int(boot, 16) != 0
                and type(seq) is int and 0 <= seq < 2**32)
        valid_age = type(age) is int and age >= 0
        fresh = (seen and valid_age and message.get("fresh") is True
                 and message.get("expired") is not True and message.get("seen") is not False
                 and type(message.get("v")) is int and message["v"] == 1)
        now = self.clock()
        with self.lock:
            old = self.samples.get(unit)
            if old and seen and old["boot"] == boot and old["seq"] is not None:
                delta = (seq - old["seq"]) % 2**32
                if delta >= 2**31:
                    return
                if delta == 0:
                    if not fresh:
                        old["fresh"] = False
                    if valid_age:
                        captured = now - age / 1000
                        if old["captured"] is None or captured < old["captured"]:
                            old["captured"] = captured
                    return
            self.samples[unit] = {
                "boot": boot if seen else None, "seq": seq if seen else None,
                "fresh": bool(fresh), "captured": now - age / 1000 if valid_age else None,
                **{key: message.get(key) for key in fields},
            }

    def _read_sample(self, unit, fields, now):
        sample = self.samples.get(unit, {})
        captured = sample.get("captured")
        age = None if captured is None else max(0, int((now - captured) * 1000 + 1e-6))
        fresh = bool(sample.get("fresh") and age is not None and age < FRESH_MS)
        result = {"age_ms": age, "fresh": fresh}
        for key in fields:
            value = sample.get(key)
            result[key] = value if fresh and number(value) else None
        return result

    def snapshot(self):
        with self.lock:
            now = self.clock()
            wheels = [dict(unit=unit, **self._read_sample(unit, WHEEL_FIELDS, now))
                      for unit in range(1, 4)]
            chassis = self._read_sample(4, CHASSIS_FIELDS, now)
            if self.error:
                status = "source_error"
            elif not self.samples:
                status = "waiting"
            else:
                status = "streaming" if all(w["fresh"] for w in wheels) else "stale"
            return dict(version=1, mode=self.mode, source=self.source, wheels=wheels, status=status,
                        chassis=chassis, battery={"supported": False})


def replay(path, state, stop):
    """Replay monitor.py host_s/rx logs at recorded monotonic intervals."""
    while not stop.is_set():
        state.clear()
        first = previous = None
        started = time.monotonic()
        saw_telemetry = False
        with path.open("rb") as stream:
            while line := stream.readline(MAX_LINE + 1):
                if len(line) > MAX_LINE:
                    raise ValueError("Oversized replay record")
                record = json.loads(line)
                if "rx" not in record:
                    continue
                stamp = record["host_s"]
                if not number(stamp) or (previous is not None and stamp < previous):
                    raise ValueError("Invalid replay timestamp")
                if first is None:
                    first = stamp
                previous = stamp
                if stop.wait(max(0, started + (stamp - first) - time.monotonic())):
                    return
                state.accept(record["rx"])
                saw_telemetry |= record["rx"].get("type") in {"drive_state", "odom_state"}
        if not saw_telemetry:
            raise ValueError("No wheel or chassis telemetry in replay")
        stop.wait(0.02)  # One nominal USB sample period before looping.


def monitor(port, state, stop):
    import serial  # Optional, used only for USB mode.
    token = f"{secrets.randbits(64) or 1:016x}"
    request = json.dumps(dict(v=1, type="hello", request=token)).encode() + b"\n"
    with serial.Serial(port, 115200, timeout=0.05, write_timeout=0.5, exclusive=True) as usb:
        if usb.write(request) != len(request):
            raise OSError("Incomplete HELLO write")
        deadline = time.monotonic() + 3
        verified = False
        buffer = bytearray()
        while not stop.is_set():
            if not verified and time.monotonic() >= deadline:
                raise TimeoutError("Monitor HELLO timed out")
            buffer.extend(usb.read(min(4096, max(1, usb.in_waiting))))
            while b"\n" in buffer:
                end = buffer.index(b"\n")
                if end > MAX_LINE:
                    raise ValueError("Oversized USB frame")
                message = json.loads(buffer[:end])
                del buffer[:end + 1]
                if not isinstance(message, dict):
                    raise ValueError("Invalid monitor frame")
                if not verified:
                    if message.get("request") != token:
                        continue
                    if not (message.get("type") == "hello" and type(message.get("v")) is int
                            and message["v"] == 1 and message.get("protocol") == "host-usb/1-monitor"
                            and message.get("purpose") == "output_disabled"
                            and message.get("motion_capable") is False
                            and type(message.get("selftest")) is int and message["selftest"] == 0):
                        raise ValueError("Incompatible monitor")
                    verified = True
                    state.clear()
                state.accept(message)
            if len(buffer) > MAX_LINE:
                raise ValueError("Unterminated USB frame")


def http_handler(state):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 3
        disable_nagle_algorithm = True

        def do_GET(self):
            if self.path not in {"/api/v1/state", "/state"}:
                self.send_error(404)
                return
            body = json.dumps(state.snapshot(), allow_nan=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_request(self, code="-", size="-"):
            # Polling is continuous. Report errors through the default logger.
            if code != 200:
                super().log_request(code, size)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--usb", metavar="PORT")
    inputs.add_argument("--replay", type=Path, metavar="JSONL")
    parser.add_argument("--bind", default="127.0.0.1", help="IPv4 address or localhost")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--cert")
    parser.add_argument("--key")
    args = parser.parse_args()
    try:
        loopback = args.bind == "localhost" or ipaddress.IPv4Address(args.bind).is_loopback
    except ValueError:
        parser.error("--bind requires an IPv4 address or localhost")
    if bool(args.cert) != bool(args.key) or (not loopback and not args.cert):
        parser.error("--cert and --key must be supplied together and are required for a LAN listener")
    is_replay = args.replay is not None
    state = State("replay" if is_replay else "monitor",
                  args.replay.name if is_replay else "Teensy USB")
    stop = threading.Event()

    def reader():
        try:
            if is_replay:
                replay(args.replay, state, stop)
            else:
                while not stop.is_set():
                    try:
                        monitor(args.usb, state, stop)
                    except OSError as err:
                        state.clear(error=True)
                        print(f"USB monitor unavailable: {err}", file=sys.stderr, flush=True)
                        # A persistent by-id path identifies the same adapter after reconnect.
                        if not Path(args.usb).is_relative_to("/dev/serial/by-id"):
                            return
                        stop.wait(2)
        except Exception as err:
            state.clear(error=True)
            print(f"Telemetry unavailable: {err}", file=sys.stderr, flush=True)

    with ThreadingHTTPServer((args.bind, args.port), http_handler(state)) as server:
        if args.cert:
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(args.cert, args.key)
            server.socket = tls.wrap_socket(server.socket, server_side=True)
        worker = threading.Thread(target=reader, daemon=True)
        worker.start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            worker.join(timeout=1)


if __name__ == "__main__":
    main()
