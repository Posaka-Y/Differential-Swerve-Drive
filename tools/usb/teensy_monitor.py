"""Portable output-disabled Teensy monitor/probe client (requires pyserial).

This client never emits production INPUT/START or motor requests. --self-test
does send rejected START/INPUT fixtures to verify the disabled capability.
"""
from __future__ import annotations
import argparse
import json
import secrets
import time
from pathlib import Path
import serial


def decode_power_read(sample):
    """TI INA228/238 raw ADC conversion with Matek nominal 200 micro-ohm shunt.

    Caller must isolate one sensor: equal-address devices cannot be separated.
    Only continuous ADC modes with both bus and shunt enabled are valid here.
    """
    die = sample.get("device_id", 0) >> 4
    mode = sample.get("adc_config_raw", 0) >> 12
    if (sample.get("type") != "power_read" or not sample.get("read_ok") or
            sample.get("manufacturer_id") != 0x5449 or die not in (0x228, 0x238) or
            mode not in (0xB, 0xF)):
        return dict(valid=False, voltage_v=None, current_a=None)
    small_range = bool(sample["config_raw"] & 0x10)
    if die == 0x228:
        shunt = sample["shunt_raw"] >> 4
        if shunt & (1 << 19):
            shunt -= 1 << 20
        shunt_v = shunt * (78.125e-9 if small_range else 312.5e-9)
        voltage = (sample["bus_raw"] >> 4) * 195.3125e-6
    else:
        shunt = sample["shunt_raw"]
        if shunt & (1 << 15):
            shunt -= 1 << 16
        shunt_v = shunt * (1.25e-6 if small_range else 5e-6)
        voltage = sample["bus_raw"] * 3.125e-3
    return dict(valid=True, device=f"INA{die:03x}", voltage_v=voltage,
                current_a=shunt_v / 0.0002, shunt_voltage_v=shunt_v,
                shunt_ohm_nominal=0.0002, calibrated=False)


class MonitorClient:
    def __init__(self, port: str, output: Path, *, allow_coil_bench=False):
        self.allow_coil_bench = allow_coil_bench
        output.parent.mkdir(parents=True, exist_ok=True)
        self.log = output.open("w", encoding="utf-8")
        self.serial = serial.Serial(port, 115200, timeout=0.02, write_timeout=0.5)
        self.buffer = bytearray()
        self.latest = {}
        self.records = []
        self.request_number = 0
        self.decode_errors = 0
        self.subscription_after = None
        # Windows CDC line-state setup can race the first OUT packet. Consume
        # initial telemetry before the first harmless HELLO request.
        self.poll(0.2)

    def close(self):
        try:
            self.serial.close()
        finally:
            self.log.close()

    def write(self, data: bytes):
        if self.serial.write(data) != len(data):
            raise IOError("Short USB write")
        self.log.write(json.dumps({"host_tx_hex": data.hex(), "host_s": time.monotonic()}) + "\n")

    def poll(self, seconds=0.05):
        deadline = time.monotonic() + seconds
        result = []
        while time.monotonic() < deadline:
            data = self.serial.read(min(4096, max(1, self.serial.in_waiting)))
            if not data:
                continue
            self.buffer.extend(data)
            while b"\n" in self.buffer:
                line, _, rest = self.buffer.partition(b"\n")
                self.buffer[:] = rest
                try:
                    value = json.loads(line)
                    if not isinstance(value, dict):
                        raise ValueError("Expected JSON object")
                except (ValueError, UnicodeError):
                    self.decode_errors += 1
                    continue
                if "motor_en" in value and value["motor_en"] != 0 and not self.allow_coil_bench:
                    raise AssertionError("Output-disabled image reported motor enable")
                if value.get("output_permitted", False):
                    raise AssertionError("Unexpected output permission")
                if value.get("type") == "central_state" and value.get("selftest") != 0:
                    raise AssertionError("MCU codec selftest failed")
                self.latest[(value.get("type"), value.get("unit_id"))] = value
                self.records.append(value)
                self.log.write(json.dumps({"host_s": time.monotonic(), "rx": value}) + "\n")
                result.append(value)
            if len(self.buffer) > 8192:
                raise AssertionError("Oversized/missing newline from device")
        return result

    def wait(self, predicate, timeout=1.5):
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            for value in self.poll(0.025):
                if predicate(value):
                    return value
        raise AssertionError("Expected USB response not received")

    def packet(self, kind, **fields):
        self.request_number += 1
        return dict(v=1, type=kind, request=f"{self.request_number:016x}", **fields)

    def call(self, kind, **fields):
        packet = self.packet(kind, **fields)
        self.write(json.dumps(packet, separators=(",", ":"), allow_nan=False).encode() + b"\n")
        return self.wait(lambda x: x.get("request") == packet["request"])


def exercise(client: MonitorClient):
    cases = []
    hello = client.call("hello")
    assert hello["protocol"] == "host-usb/1-monitor" and not hello["motion_capable"]
    assert hello["selftest"] == 0 and hello["build"] != "00000000"
    reset_fields = {} if client.subscription_after is None else dict(subscription_after=client.subscription_after)
    assert client.call("monitor_reset", **reset_fields)["code"] == "MONITOR_RESET"
    cases.append("hello/build/MCU selftests/output disabled")

    def malformed(data, code):
        client.write(data)
        result = client.wait(lambda x: x.get("type") == "error" and x.get("code") == code)
        assert result["motor_en"] == 0
        cases.append(code)

    malformed(b"[]\n", "BAD_JSON")
    malformed(b'{"v":\n', "BAD_JSON")
    malformed(b'{"v":1,"type":"hello","request":"0000000000000001"}{}\n', "TRAILING_DATA")
    malformed(b'x' * 900 + b'\n', "LINE_TOO_LONG")
    malformed(b'\x00\n', "BAD_CHARACTER")
    client.write(b'{"v":1')
    client.wait(lambda x: x.get("code") == "LINE_TIMEOUT")
    client.write(b'\n')
    cases.append("partial-line timeout and resync")
    packet = client.packet("hello")
    encoded = json.dumps(packet).encode() + b"\n"
    client.write(encoded[:9]);client.poll(0.02);client.write(encoded[9:])
    assert client.wait(lambda x: x.get("request") == packet["request"])["type"] == "hello"
    cases.append("partial reads")
    assert client.call("hello", extra=1)["code"] == "UNKNOWN_FIELD"
    client.request_number += 1
    bad = {"v": 2, "type": "hello", "request": f"{client.request_number:016x}"}
    malformed(json.dumps(bad).encode() + b"\n", "BAD_VERSION")

    source = f"{secrets.randbits(64) or 1:016x}"
    opened = client.call("probe_open", source_boot=source)
    assert opened["probe_only"] and opened["type"] == "probe_open"
    token = opened["probe_token"]
    seq = 1

    def probe(**changes):
        fields = dict(source_boot=source, probe_token=token, seq=f"{seq:016x}",
                      age_ms=0, connected=True, r1=True, options=False,
                      circle=False, neutral=False, vx_mps=0.1, vy_mps=-0.1, omega_rad_s=0.2)
        fields.update(changes)
        return client.call("input_probe", **fields)

    assert probe()["code"] == "PROBE_ACCEPTED"
    assert probe()["code"] == "REPLAY"
    for changes, code in ((dict(r1=1), "BAD_BOOL"),
                          (dict(vx_mps="0.1"), "BAD_NUMBER"),
                          (dict(vx_mps=2), "OUT_OF_RANGE"),
                          (dict(neutral=True), "INCONSISTENT_INPUT"),
                          (dict(probe_token="ffffffffffffffff"), "STALE_SOURCE")):
        token = client.call("probe_open", source_boot=source)["probe_token"]
        seq = 1
        assert probe(**changes)["code"] == code
        assert probe()["code"] == "PROBE_ACCEPTED"
    cases.append("probe typing/range/replay/token validation")
    client.poll(0.22)
    seq += 1
    assert probe()["code"] == "STALE_SOURCE"
    opened = client.call("probe_open", source_boot=source)
    assert opened["probe_token"] != token
    token = opened["probe_token"]
    seq = 1
    assert probe(age_ms=150)["code"] == "INPUT_EXPIRED"
    cases.append("150ms boundary, latched expiry and new probe token")
    for kind in ("start", "input", "config", "mode"):
        assert client.call(kind)["code"] == "OUTPUT_DISABLED"
    assert client.call("stop")["code"] == "ALREADY_OUTPUT_DISABLED"
    cases.append("start/input/config/mode rejected; stop remains disabled")

    opened = client.call("probe_open", source_boot=source)
    token = opened["probe_token"]
    seq = 1
    start = time.monotonic()
    while time.monotonic() - start < 2:
        # Options and circle are logged only; this image cannot enable output.
        result = probe(options=bool(seq & 1), circle=bool(seq & 2))
        assert result["code"] == "PROBE_ACCEPTED"
        seq += 1
        client.poll(0.005)
    client.call("stop")
    cases.append("continuous input probe including Options/circle; power stays off")
    return cases, hello


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=12)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--i2c-probe", action="store_true", help="address-only Matek probe on Teensy I2C0 (monitor dev.5+)")
    parser.add_argument("--require-nodes", action="store_true")
    parser.add_argument("--led-estop-display", action="store_true", help="request LED red double-flash (latched), no motor permission")
    parser.add_argument("--led-probe", action="store_true", help="LED OPEN/CHALLENGE only on configured Classic CAN bus; no BIND/STATE")
    parser.add_argument("--power-read", action="store_true", help="read voltage/current at 0x45; connect only one Matek sensor")
    parser.add_argument("--subscription-after", type=int, help="resume bench subscription counter after a known previous high-water mark")
    args = parser.parse_args()
    if not 1 <= args.seconds <= 300:
        parser.error("seconds must be 1..300")
    client = MonitorClient(args.port, args.output)
    client.subscription_after = args.subscription_after
    try:
        cases, hello = exercise(client) if args.self_test else ([], client.call("hello"))
        if not args.self_test:
            reset_fields = {} if client.subscription_after is None else dict(subscription_after=client.subscription_after)
            assert client.call("monitor_reset", **reset_fields)["code"] == "MONITOR_RESET"
        i2c = client.call("i2c_probe") if args.i2c_probe else None
        if i2c is not None:
            assert i2c.get("type") == "i2c_probe", "I2C probe not supported by target"
        led = client.call("led_probe") if args.led_probe else None
        if args.led_estop_display:
            led = client.call("led_estop_display")
            assert led.get("confirmed"), "LED ESTOP display not confirmed"
        power = client.call("power_read") if args.power_read else None
        if power is not None:
            power["measurement"] = decode_power_read(power)
        client.poll(args.seconds)
        nodes = [client.latest.get(("drive_state", i)) for i in (1, 2, 3)]
        odom = client.latest.get(("odom_state", 4))
        health = client.latest.get(("central_state", None))
        assert health and health["selftest"] == 0 and health["motor_en"] == 0
        assert client.decode_errors == 0
        result = dict(hello=hello, cases=cases, i2c_probe=i2c, power_read=power, led_probe=led, drive_nodes=nodes, odometry=odom,
                      central=health, received=len(client.records), decode_errors=client.decode_errors)
        args.output.with_suffix(args.output.suffix + ".summary.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if args.require_nodes:
            assert all(x and x["fresh"] for x in nodes), "Not all three drive streams are fresh"
            assert odom and odom["fresh"], "Odometry stream is not fresh"
        print(json.dumps({"cases": len(cases), "received": len(client.records),
                          "drive_fresh": [bool(x and x["fresh"]) for x in nodes],
                          "odom_fresh": bool(odom and odom["fresh"]), "i2c_probe": i2c, "power_read": power, "led_probe": led, "health": health}, ensure_ascii=True))
    finally:
        client.close()


if __name__ == "__main__":
    main()
