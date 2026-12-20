"""Single-owner acquisition. Only HELLO and TIME_SYNC are transmitted."""
import json
import math
import os
import select
import stat
import time
from http.client import HTTPConnection

from tools.constants.robot_constants import CONSTANTS_HASH
from tools.link import dsd_link as link
from .telemetry import Telemetry


def tty_path(port):
    try:
        return os.path.realpath(port).startswith("/dev/tty") and stat.S_ISCHR(os.stat(port).st_mode)
    except OSError:
        return False


def acquire(api_port, port):
    http = HTTPConnection("127.0.0.1", api_port, timeout=1)
    try:
        try:
            http.connect()
        except ConnectionRefusedError:
            if not port:
                raise ValueError("monitor unavailable; no standalone port specified") from None
            if not tty_path(port):
                raise ValueError("standalone port must resolve to a tty")
            import serial
            with serial.Serial(port, 115200, timeout=0, write_timeout=.1, exclusive=True) as usb:
                return "direct", read_link(usb, usb, "serial")
        http.request("GET", "/api/v1/state")
        response = http.getresponse()
        if response.status != 200:
            raise ValueError(f"monitor HTTP {response.status}")
        state = json.loads(response.read(1048577))
        if (state["source"], state["version"], state["mode"]) != ("dsd_ros2", 1, "monitor"):
            raise ValueError("unsupported monitor")
        return "monitor", state
    finally:
        http.close()


def read_link(reader, writer, transport):
    decoder, sync = link.Decoder(), link.TimeSyncEstimator()
    extra = Telemetry(transport)
    samples = {}
    writer.write(link.encode(link.HELLO, 1, link.LAYOUT[link.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0)))
    start = time.monotonic()
    seq = 2
    tx = None
    previous = None
    while time.monotonic() - start < 1.85:
        if previous is None and time.monotonic() - start >= .75 and link.STATE_FAST in samples:
            previous = snapshot(samples, extra, sync, decoder)
            began = time.monotonic()
        if seq <= 6 and time.monotonic() - start >= (seq-2)*.4:
            tx = time.monotonic_ns()
            writer.write(link.encode(link.TIME_SYNC, seq, link.SYNC_REQ.pack(tx)))
            seq += 1
        if not select.select([reader], [], [], .01)[0]:
            continue
        data = os.read(reader.fileno(), 4096)
        rx_ns = time.monotonic_ns()
        if not data:
            raise EOFError("central disconnected")
        for packet in decoder.feed(data):
            kind = packet.type
            if kind == link.TIME_SYNC and len(packet.payload) == link.SYNC_RESP.size:
                exchange = link.SYNC_RESP.unpack(packet.payload)
                if exchange[0] == tx:
                    extra.synchronize(sync, *exchange, rx_ns)
            elif kind in link.LAYOUT and len(packet.payload) == link.LAYOUT[kind].size:
                values = link.LAYOUT[kind].unpack(packet.payload)
                if kind == link.HELLO:
                    role, build, digest, boot, epoch = values
                    if role != 1 or not boot or digest != CONSTANTS_HASH:
                        raise ValueError("invalid HELLO or constants mismatch")
                    if link.HELLO in samples:
                        raise ValueError("identity changed during inspection")
                    samples.clear()
                if kind == link.HELLO or link.HELLO in samples:
                    samples[kind] = (time.monotonic(), values)
                    extra.observe(kind, *values)
    if link.STATE_FAST not in samples:
        raise ValueError("no bound central state")

    result = snapshot(samples, extra, sync, decoder)
    if previous:
        result.update(previous=previous, window_ms=round((time.monotonic()-began)*1000))
    return result


def snapshot(samples, extra, sync, decoder):
    _, build, digest, boot, epoch = samples[link.HELLO][1]

    def age(kind, limit=100):
        if kind not in samples:
            return dict(fresh=False, age_ms=None)
        ms = int((time.monotonic()-samples[kind][0])*1000)
        return dict(fresh=ms < limit, age_ms=ms)

    us, *v = samples[link.STATE_FAST][1]
    central = dict(age(link.STATE_FAST), boot_id=boot, control_epoch=epoch, op_state=v[6])
    fields = dict(extra.fields(us, sync), build_id=build, constants_hash=hex(digest),
                  motor_en=v[8], degraded_flags=v[9], op_reason=v[7], drops=decoder.drops)
    wheels = [age(link.DRIVE_STATE) for _ in range(3)]
    if link.DRIVE_STATE in samples:
        _, *d = samples[link.DRIVE_STATE][1]
        for i, wheel in enumerate(wheels):
            wheel.update(steer_rad=math.radians(d[i]), unit_state=d[12+i], fault_code=d[15+i],
                         can_tec=d[18+i], can_rec=d[21+i])
    upper = age(link.UPPER_STATE)
    if link.UPPER_STATE in samples:
        upper.update(limit_flags=samples[link.UPPER_STATE][1][-3])
    power = age(link.POWER_DIAG, 1000)
    if link.POWER_DIAG in samples:
        power.update(usb_drops=samples[link.POWER_DIAG][1][5], can_drops=samples[link.POWER_DIAG][1][6])
    diag = dict(age(link.STATE_FAST), status=[dict(name="Central", values=fields)])
    return dict(central=central, wheels=wheels, upper=upper, diagnostics=diag, power=power)
