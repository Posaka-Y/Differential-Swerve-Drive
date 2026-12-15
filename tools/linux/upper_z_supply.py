"""Central V2 idle-only supply observation for the supported Z probe.

The only USB request is 'battery'. These commissioning windows do not provide
short-circuit protection or authorize contactor closure.
"""
import argparse
import json
import time
from pathlib import Path


class SupplyFault(RuntimeError):
    pass


def integer(value):
    if type(value) is not int:
        raise SupplyFault("invalid integer field")
    return value


class SupplyGuard:
    def __init__(self, link, clock=time.monotonic):
        self.link = link
        self.clock = clock
        self.buffer = bytearray()
        self.monitor = self.report = self.sample = None
        self.sequence = self.baseline = self.ms = None
        self.good = 0
        self.next_query = 0
        self.failed = False
        self.latest = None
        self.link.reset_input_buffer()

    def _record(self, d, now):
        if not isinstance(d, dict) or "error" in d:
            raise SupplyFault("bad central report")
        if d.get("monitor") == 2:
            if (d.get("port") != "idle" or integer(d.get("motor_en")) != 0
                    or integer(d.get("usb_fault_n")) != 1 or integer(d.get("estop_n")) != 0):
                raise SupplyFault("central not idle or stop input active")
            self.monitor = now
            return
        ports = d.get("battery")
        if (d.get("battery_v") != 1 or not isinstance(ports, list) or len(ports) != 2
                or not all(isinstance(p, dict) for p in ports)
                or [p.get("port") for p in ports] != ["J511", "J512"]):
            raise SupplyFault("missing battery pair")
        ms = integer(d.get("ms"))
        if ms < 0 or (self.ms is not None and ms <= self.ms):
            raise SupplyFault("central clock repeated or reset")
        for p in ports:
            if (p.get("valid") is not True or p.get("status") != "OK"
                    or not 0 <= integer(p.get("age_ms")) <= 280):
                raise SupplyFault("invalid or stale sensor")
        volts = tuple(integer(p.get("voltage_mv")) for p in ports)
        current = tuple(integer(p.get("current_ma")) for p in ports)
        seq = tuple(integer(p.get("samples")) for p in ports)
        if min(seq) < 1 or (self.sequence and any(a < b for a,b in zip(seq,self.sequence))):
            raise SupplyFault("sensor counter reset")
        if not all(21000 <= v <= 25500 for v in volts):
            raise SupplyFault(f"voltage outside diagnostic window {volts}")
        if sum(map(abs,current)) > 8000:
            raise SupplyFault(f"combined absolute current above 8000 mA {current}")
        if self.baseline is None:
            self.baseline = volts
        if any(ref-v > 1200 for ref,v in zip(self.baseline,volts)):
            raise SupplyFault(f"input voltage drop {volts}")
        if self.sequence is None or all(a > b for a,b in zip(seq,self.sequence)):
            self.sample = now-max(p["age_ms"] for p in ports)/1000
            self.sequence = seq
            self.good += 1
        self.latest = dict(ms=ms, voltage_mv=volts, current_ma=current, samples=seq)
        self.report, self.ms = now, ms

    def _check_age(self, now):
        for stamp, limit, name in ((self.monitor,.75,"central"), (self.report,.25,"report"),
                                   (self.sample,.38,"sample")):
            if stamp is not None and now-stamp >= limit:
                raise SupplyFault(f"stale {name}")

    def _poll(self, warming):
        now = self.clock()
        self._check_age(now)
        if self.link.in_waiting:
            self.buffer.extend(self.link.read(min(4096,self.link.in_waiting)))
            while b"\n" in self.buffer:
                line, _, self.buffer = self.buffer.partition(b"\n")
                try:
                    data = json.loads(line)
                except ValueError:
                    if self.monitor is None:
                        continue  # initial partial line after opening USB
                    raise SupplyFault("invalid JSON")
                self._record(data, now)
            if len(self.buffer) >= 4096:
                raise SupplyFault("oversized central record")
        if self.monitor is not None and now >= self.next_query:
            if self.link.write(b"battery\n") != 8:
                raise SupplyFault("short USB write")
            self.next_query = now+.10
        self._check_age(self.clock())
        ready = self.monitor is not None and self.good >= 3
        if not warming and not ready:
            raise SupplyFault("supply not ready")
        return ready

    def check(self, *, warming=False):
        if self.failed:
            raise SupplyFault("previous fault latched")
        try:
            return self._poll(warming)
        except BaseException:
            self.failed = True
            raise

    def wait_ready(self):
        until = self.clock()+3
        while self.clock() < until:
            if self.check(warming=True):
                return
            time.sleep(.004)
        self.failed = True
        raise SupplyFault("missing fresh startup reports")


def main():
    import serial
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=5, choices=range(1,61), metavar="1..60")
    args = parser.parse_args()
    port, = Path("/dev/serial/by-id").glob("*Central_V2*")
    with serial.Serial(str(port),115200,timeout=0,write_timeout=.02,exclusive=True) as link:
        guard = SupplyGuard(link)
        guard.wait_ready()
        deadline = time.monotonic()+args.seconds
        previous = None
        while time.monotonic() < deadline:
            guard.check()
            if guard.sequence != previous:
                print(json.dumps(guard.latest), flush=True)
                previous = guard.sequence
            time.sleep(.004)


if __name__ == "__main__":
    main()
