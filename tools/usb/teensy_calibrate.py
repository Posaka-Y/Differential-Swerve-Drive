"""Jig zero through Teensy USB; never requests motor power or motion.

Inspect by default. Saving requires --save-zero --jig-fixed --motor-power-off.
No automatic retries after ARM/COMMIT or an uncertain result.
"""
import argparse
import json
import time
from pathlib import Path

import serial


class Client:
    def __init__(self, port, log):
        self.port, self.log = port, log
        self.sequence = time.time_ns() // 1000
        # Let CDC line-state setup settle before the first request, as in
        # teensy_monitor. Never retry ARM/COMMIT to compensate for this race.
        deadline = time.monotonic() + .2
        while time.monotonic() < deadline:
            line = self.port.readline()
            if line:
                self.log.write(json.dumps(dict(direction="rx_initial", raw=line.decode(errors="replace"))) + "\n")
        self.log.flush()

    def request(self, kind, **fields):
        self.sequence += 1
        request = f"{self.sequence:016x}"
        value = dict(v=1, type=kind, request=request, **fields)
        self.log.write(json.dumps(dict(direction="tx", value=value)) + "\n")
        self.log.flush()
        self.port.write((json.dumps(value) + "\n").encode())
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            line = self.port.readline()
            if not line:
                continue
            value = json.loads(line)
            self.log.write(json.dumps(dict(direction="rx", value=value)) + "\n")
            if value.get("motor_en", 0) != 0:
                raise RuntimeError("Motor power is enabled; calibration stopped")
            if value.get("request") == request:
                if value.get("type") == "error":
                    raise RuntimeError(value.get("code", "USB error"))
                return request, value
        raise TimeoutError(f"No response to {kind}; do not retry save automatically")


def calibrate(client, unit, save=False):
    _, hello = client.request("hello")
    if not hello.get("calibration_capable") or hello.get("selftest"):
        raise RuntimeError("Teensy calibration capability/selftest unavailable")
    client.request("monitor_reset")
    deadline = time.monotonic() + 4
    while True:
        _, status = client.request("calibration_status", unit_id=unit)
        if status["ready"]:
            break
        if time.monotonic() >= deadline:
            raise RuntimeError("Target not ready: check CAN, calibration-capable drive FW, jig stability and power OFF")
        time.sleep(.05)
    if not save:
        return status
    fields = dict(unit_id=unit, central_boot=status["central_boot"],
                  node_boot=status["node_boot"], jig_fixed=True, motor_power_off=True)
    request, _ = client.request("calibration_arm", **fields)
    deadline = time.monotonic() + .35
    while True:
        _, status = client.request("calibration_status", unit_id=unit)
        if status["phase"] == 2:
            break
        if status["phase"] == 5 or time.monotonic() >= deadline:
            raise RuntimeError("ARM unconfirmed; no COMMIT sent")
    client.request("calibration_commit", arm_request=request, **fields)
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        _, status = client.request("calibration_status", unit_id=unit)
        if status["phase"] == 4:
            if status["result"] != 0 or status["result_flags"] & 7 != 1:
                raise RuntimeError("Invalid save result")
            return status
        if status["phase"] == 5:
            raise RuntimeError(f"Save rejected or uncertain: {status}")
    raise TimeoutError("Save result unknown; inspect Flash before any new attempt")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--unit", required=True, type=int, choices=(1, 2, 3))
    parser.add_argument("--output", required=True)
    parser.add_argument("--save-zero", action="store_true")
    parser.add_argument("--jig-fixed", action="store_true")
    parser.add_argument("--motor-power-off", action="store_true")
    args = parser.parse_args()
    if args.save_zero and not (args.jig_fixed and args.motor_power_off):
        parser.error("Saving requires --jig-fixed --motor-power-off")
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as log, serial.Serial(args.port, 115200, timeout=.05, write_timeout=1) as port:
        result = calibrate(Client(port, log), args.unit, args.save_zero)
    Path(str(path) + ".summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
