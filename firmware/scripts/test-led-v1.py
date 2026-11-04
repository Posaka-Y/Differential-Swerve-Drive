"""LED v1 bench only: CANable 1Mbps; state/event demo and protocol checks.

No motor commands. Requires an isolated LED bench bus, gs-usb,
python-can and libusb-package. Select adapter with --serial.
"""
import argparse
import json
import secrets
import struct
import time
import can
import libusb_package
from usb.backend import libusb1
from gs_usb.gs_usb import GsUsb
from gs_usb.gs_usb_frame import GsUsbFrame, GS_USB_NONE_ECHO_ID
from gs_usb.constants import GS_CAN_MODE_ONE_SHOT


class Bench:
    def __init__(self, dev):
        self.dev = dev
        self.session = self.seq = self.event_seq = self.errors = self.echoes = 0
        self.status = None
        self.ident = None
        self.seen = set()

    def send(self, ident, data):
        self.dev.send(GsUsbFrame(can_id=ident, data=list(data)))

    def read(self, seconds):
        results = []
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            rx = GsUsbFrame()
            if not self.dev.read(rx, timeout_ms=5):
                continue
            if rx.echo_id != GS_USB_NONE_ECHO_ID:
                self.echoes += 1
                continue
            if rx.is_error_frame:
                self.errors += 1
                continue
            if rx.is_extended_id or rx.is_remote_frame or rx.can_dlc != 8:
                continue
            data = bytes(rx.data[:8])
            results.append((rx.arbitration_id, data))
            if rx.arbitration_id == 0x686:
                self.status = data
                self.seen.add(data[1])
            if rx.arbitration_id == 0x6A6:
                self.ident = data.hex()
        return results

    def connect(self):
        nonce = secrets.randbits(32) | 1
        self.send(0x626, struct.pack('<IB3x', nonce, 1))
        challenge = None
        for ident, data in self.read(.08):
            if ident == 0x696 and struct.unpack_from('<I', data)[0] == nonce:
                challenge = data
        assert challenge is not None, 'No matching LED challenge'
        self.send(0x636, challenge)
        self.session, self.seq, self.event_seq = nonce & 65535, 0, 0
        self.status = None
        self.read(.12)
        assert self.status is not None and self.status[6] & 8, 'No bound STATUS'
        assert struct.unpack_from('<H', self.status, 2)[0] == self.session

    def state(self, flags=0, battery=75, detail=0):
        self.seq += 1
        data = struct.pack('<HHHBB', self.session, self.seq, flags, battery, detail)
        self.send(0x606, data)
        return data

    def hold(self, flags, expected, seconds=1., detail=0, battery=75):
        end = time.monotonic() + seconds
        matched = False
        while time.monotonic() < end:
            self.state(flags, battery, detail)
            for ident, data in self.read(.05):
                if ident == 0x686 and data[1] == expected and data[6] & 1:
                    matched = True
        assert matched, f'Expected active LED_{expected:02d}, status={self.status}'
        print(json.dumps({'pattern': expected, 'status': 'PASS'}), flush=True)

    def event(self, event_id):
        self.hold(0, 0, .15)
        self.event_seq += 1
        self.send(0x616, struct.pack('<HHB3x', self.session, self.event_seq, event_id))
        matched = False
        for _ in range(4):
            self.state()
            for ident, data in self.read(.05):
                if ident == 0x686 and data[1] == event_id:
                    matched = True
        assert matched, f'Event {event_id} not observed'
        # Clear it through a high-priority warning, then back to base.
        self.hold(1 << 4, 9, .15)
        self.hold(0, 0, .15)
        print(json.dumps({'event': event_id, 'status': 'PASS'}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', required=True)
    parser.add_argument('--seconds', type=float, default=1.)
    opts = parser.parse_args()
    if not .2 <= opts.seconds <= 10:
        parser.error('--seconds must be .2..10')
    assert libusb1.get_backend(find_library=libusb_package.find_library)
    devices = [d for d in GsUsb.scan() if d.gs_usb.serial_number == opts.serial]
    assert len(devices) == 1, 'Expected exactly one matching adapter'
    dev = devices[0]
    timing = can.BitTiming.from_sample_point(f_clock=dev.device_capability.fclk_can,
                                            bitrate=1_000_000, sample_point=75)
    dev.set_timing(1, timing.tseg1 - 1, timing.tseg2, timing.sjw, timing.brp)
    bench = Bench(dev)
    try:
        dev.start(flags=GS_CAN_MODE_ONE_SHOT)
        bench.read(.6)  # allow any preceding host lease to expire
        bench.connect()
        states = [(0,0), (1<<10,2), (1<<9,3), (1<<7,4), (1<<5,7),
                  (1<<2,8), (1<<4,9), (1<<1,10), (1<<3,11),
                  (1,12), (1<<6,13), (1<<8,15)]
        for flags, pattern in states:
            bench.hold(flags, pattern, opts.seconds, detail=60 if pattern == 13 else 0)
        for target in range(1,6):
            bench.hold(1<<7, 4, .3, detail=target)
        for event_id in (1,5,6,14,16,17,18):
            bench.event(event_id)
        # Duplicate state must not change display or extend the 500ms lease.
        bench.hold(0,0,.2)
        last = bench.state()
        altered = bytearray(last)
        altered[4] = 1
        bench.send(0x606, altered)
        bench.read(.15)
        assert bench.status[1] == 0 and bench.status[7] > 0
        bench.hold(1,12,.2)
        stale = bench.state(1)
        bench.read(.65)
        bench.send(0x606, stale)
        bench.read(.05)
        bench.connect()
        assert bench.status[1] == 12 and bench.status[6] & 2, 'ESTOP not retained over link loss'
        bench.hold(0,0,.25)
        bench.read(.65)
        bench.connect()
        assert bench.status[1] == 11 and bench.status[6] & 4, 'Expected timeout before first new state'
        bench.hold(0,0,1.2)
        assert bench.ident, 'No firmware IDENT received'
        assert bench.errors == 0, f'CAN errors: {bench.errors}'
        assert bench.seen == set(range(19)), bench.seen
        print(json.dumps({'result':'PASS', 'patterns':sorted(bench.seen),
                          'ident':bench.ident, 'errorFrames':bench.errors,
                          'usbEchoesExcluded':bench.echoes,
                          'endState':'host disconnected; LED will show communication loss'}), flush=True)
    finally:
        dev.stop()


if __name__ == '__main__':
    main()
