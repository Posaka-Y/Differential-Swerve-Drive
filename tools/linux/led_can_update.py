#!/usr/bin/env python3
"""J401 LED F303K8. Read identity by default. Use --install-from or --install-uid for transfer."""
import struct
import time

from drive_can_update import RUN_RETRY_S
from odom_can_update import ClassicUpdater, OdomBus, classic_cli, load_classic_release

PROFILE = 'led-f303k8-v1-page4'
MARKER = b'DSD-F303-LED--V1'


def load_release(folder):
    return load_classic_release(folder, PROFILE, 'led', 'led_boot_f303.bin', 'led_can_f303.bin',
                                0x08002000, 8192, 8192, 0x20003000, MARKER)


class LedDecoder:
    """Require a live power-off display and a matching identity after the restart."""
    def __init__(self):
        self.tag = self.session = self.seq = 0
        self.moving = False
        self.status_at = self.ident_at = -10

    def feed(self, ident, data, tick):
        if len(data) != 8:
            return
        now = time.monotonic()
        if ident == 0x6a6:
            self.tag = struct.unpack_from('<I', data)[0] if data[4:] == b'\x00\x01\x00\x02' else 0
            self.ident_at = now
        if ident == 0x686:
            version, active, session, seq, flags, _ = struct.unpack('<BBHHBB', data)
            if version != 1 or active != 15 or flags != 9 or not session or not seq:
                self.moving = False
                self.session = self.seq = 0
                return
            self.moving = (self.session == session and seq > self.seq and now-self.status_at < .5)
            self.session, self.seq, self.status_at = session, seq, now

    def healthy(self):
        now = time.monotonic()
        return bool(self.tag and self.moving and now-self.status_at < .5 and now-self.ident_at < 1.5)

    def fields(self):
        return dict(tag=f'{self.tag:08x}', display=15, profile=2, sequence=self.seq, bound=True, fresh=True)


class LedBus(OdomBus):
    mode = 'led-update'
    ack_id = 0x6d6
    decoder_type = LedDecoder


class LedUpdater(ClassicUpdater):
    unit = 6

    def identity(self, event):
        end = time.monotonic()+4
        while time.monotonic() < end:
            self.receive()
            if self.bus.decoder.healthy():
                event('identity', **self.bus.decoder.fields())
                return
        raise TimeoutError('missing LED profile 2 identity or fresh power-off status')

    def run_application(self, unit, uid, session, size, tag, old_boot, event):
        # LED has no persistent boot counter. Discard all pre-DONE records.
        self.bus.decoder = LedDecoder()
        self.bus.frames.clear()
        end = time.monotonic()+10
        retry_at = 0
        while time.monotonic() < end:
            now = time.monotonic()
            if now >= retry_at:
                self.send(unit, b'RUN!', session, size, uid)
                retry_at = now+RUN_RETRY_S
            self.receive()
            decoder = self.bus.decoder
            if decoder.tag == tag and decoder.healthy():
                event('application_hello', unit=unit, **decoder.fields(), retries=dict(self.retries),
                      **self.monitor_stats())
                return
        raise TimeoutError('LED Flash verified, fresh power-off status and expected identity missing')


if __name__ == '__main__':
    classic_cli(__doc__, load_release, LedBus, LedUpdater)
