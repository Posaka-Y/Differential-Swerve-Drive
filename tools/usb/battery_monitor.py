"""Read-only USB battery monitor: live volts/amps, JSONL/CSV and summary.

Example: python tools/usb/battery_monitor.py --port /dev/ttyACM1 \
  --output .local/firmware/tests/battery/monitor.jsonl --seconds 30
Requires pyserial. Never sends power, motor, calibration or sensor-config requests.
"""
import argparse
import csv
import json
import math
import time
from pathlib import Path
import serial

ADDRESSES = (0x45, 0x44)
VALUES = ("voltage_v", "current_a", "power_w")


def validate_state(packet):
    if packet.get("motor_en") != 0 or packet.get("output_permitted") is not False:
        raise ValueError("Unexpected output permission")
    if packet.get("selftest") != 0 or packet.get("can_enabled") is not False:
        raise ValueError("Unexpected monitor capability/selftest")
    sensors = packet.get("sensors", [])
    if len(sensors) != 2 or {s.get("address") for s in sensors} != set(ADDRESSES):
        raise ValueError("Expected two distinct battery addresses")
    for s in sensors:
        if s.get("valid"):
            if s.get("status") != "OK":
                raise ValueError("Valid reading with a fault status")
            if any(type(s.get(k)) not in (int, float) or not math.isfinite(s[k]) for k in VALUES):
                raise ValueError("Invalid numeric measurement")
            if not 0 <= s["voltage_v"] <= 85 or not 0 <= s.get("read_age_ms", 1001) <= 1000:
                raise ValueError("Out-of-range or stale reading")
        elif any(s.get(k) is not None for k in VALUES):
            raise ValueError("Failed reading exposes old values")
    return sensors


class Client:
    def __init__(self, port, log, csv_writer):
        self.port, self.log, self.csv = port, log, csv_writer
        self.buffer = bytearray()
        self.request = 0
        self.decode_errors = 0
        self.latest = None
        self.raw = None
        self.samples = {a: dict(valid=0, invalid=0, min_v=None, max_v=None,
                                min_a=None, max_a=None) for a in ADDRESSES}

    def poll(self, seconds):
        result = []
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            data = self.port.read(min(4096, max(1, self.port.in_waiting)))
            self.buffer.extend(data)
            while b"\n" in self.buffer:
                line, _, rest = self.buffer.partition(b"\n")
                self.buffer[:] = rest
                try:
                    value = json.loads(line)
                    if not isinstance(value, dict):
                        raise ValueError("Not a JSON object")
                except (ValueError, UnicodeError):
                    self.decode_errors += 1
                    continue
                host_s = time.time()
                self.log.write(json.dumps(dict(host_s=host_s, rx=value), allow_nan=False) + "\n")
                if value.get("motor_en") != 0 or value.get("output_permitted") is not False:
                    raise ValueError("Unexpected output permission")
                if value.get("type") == "battery_state":
                    for sensor in validate_state(value):
                        address = sensor["address"]
                        stats = self.samples[address]
                        valid = sensor["valid"]
                        stats["valid" if valid else "invalid"] += 1
                        if valid:
                            for key, field in (("v", "voltage_v"), ("a", "current_a")):
                                n = sensor[field]
                                stats["min_" + key] = n if stats["min_" + key] is None else min(n, stats["min_" + key])
                                stats["max_" + key] = n if stats["max_" + key] is None else max(n, stats["max_" + key])
                        self.csv.writerow(dict(host_s=host_s, firmware_ms=value["ms"],
                                               address=f"0x{address:02x}",
                                               **{k: sensor.get(k) for k in CSV_SENSOR_FIELDS}))
                    self.latest = value
                elif value.get("type") == "battery_raw":
                    self.raw = value
                result.append(value)
            if len(self.buffer) > 8192:
                raise ValueError("Oversized USB line")
        self.log.flush()
        return result

    def call(self, kind):
        if kind not in ("hello", "snapshot", "raw"):
            raise ValueError("Read-only client")
        self.request += 1
        request = f"{self.request:016x}"
        self.port.write((json.dumps(dict(v=1, type=kind, request=request)) + "\n").encode())
        end = time.monotonic() + 2
        while time.monotonic() < end:
            for value in self.poll(.025):
                if value.get("request") == request:
                    if value["type"] == "error":
                        raise RuntimeError(value["code"])
                    return value
        raise TimeoutError(f"No response to {kind}")


CSV_SENSOR_FIELDS = ("device", "valid", "status", "sequence", "read_age_ms",
                     "voltage_v", "current_a", "power_w", "temperature_c",
                     "net_mah", "net_wh", "integrated_ms", "unobserved_ms",
                     "good_reads", "bad_reads", "consecutive_bad")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--require-both", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    if not 1 <= args.seconds <= 3600:
        ap.error("seconds must be 1..3600")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as log, args.output.with_suffix(args.output.suffix + ".csv").open("x", newline="") as f, \
            serial.Serial(args.port, 115200, timeout=.02, write_timeout=.5) as port:
        writer = csv.DictWriter(f, fieldnames=("host_s", "firmware_ms", "address", *CSV_SENSOR_FIELDS))
        writer.writeheader()
        client = Client(port, log, writer)
        client.poll(.2)
        hello = client.call("hello")
        if hello.get("protocol") != "host-usb/1-battery" or hello.get("selftest") != 0:
            raise ValueError("Battery monitor not running")
        client.call("raw")
        end = time.monotonic() + args.seconds
        printed = 0
        interrupted = False
        try:
            while time.monotonic() < end:
                client.poll(.1)
                if not args.quiet and client.latest and time.monotonic() - printed >= 1:
                    printed = time.monotonic()
                    print(" | ".join(f"0x{s['address']:02x}: " + (
                        f"{s['voltage_v']:.3f} V {s['current_a']:+.4f} A {s['power_w']:+.3f} W"
                        if s["valid"] else s["status"]) for s in client.latest["sensors"]), flush=True)
        except KeyboardInterrupt:
            interrupted = True
        summary = dict(hello=hello, raw=client.raw, samples=client.samples,
                       latest=client.latest, decode_errors=client.decode_errors, interrupted=interrupted)
        args.output.with_suffix(args.output.suffix + ".summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps(dict(samples=client.samples, decode_errors=client.decode_errors)))
        if args.require_both:
            if not client.latest or not client.latest.get("sampling") or not all(s["valid"] for s in client.latest["sensors"]) or client.decode_errors:
                raise RuntimeError("Both battery channels are not valid; inspect the saved summary")


if __name__ == "__main__":
    main()
