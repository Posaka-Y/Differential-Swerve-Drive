"""Decode the existing F405 bench sensor-v2 protocol, never actuator commands."""
import math
import struct
import zlib
from collections import Counter

SIZES = {0x304: (1, 32), 0x314: (2, 32), 0x324: (3, 16), 0x344: (5, 24), 0x354: (6, 24), 0x364: (7, 24)}


class Decoder:
    def __init__(self):
        self.pending = {}
        self.last = {}
        self.errors = Counter()
        self.gaps = Counter()
        self.samples = Counter()
        self.ident = None
        self.latest = {}

    def feed(self, rid, data, host_s):
        if rid == 0x6c4 and len(data) == 8:
            self.ident = dict(build=f'{struct.unpack_from("<I", data)[0]:08x}', schema=data[4], config=data[5], who_am_i=data[6], selftest=data[7])
            return None
        if rid not in SIZES or len(data) != 8:
            return None
        tag, index = struct.unpack_from('<HB', data)
        kind, n = SIZES[rid]
        total = n + 36
        count = (total + 4) // 5
        if index >= count:
            self.errors['fragment_index'] += 1
            self.pending.pop(rid, None)
            return None
        if index == 0:
            if rid in self.pending:
                self.errors['incomplete_replaced'] += 1
            self.pending[rid] = (tag, 0, bytearray(), host_s)
        if rid not in self.pending:
            self.errors['orphan_fragment'] += 1
            return None
        oldtag, expected, block, started = self.pending[rid]
        if host_s - started >= .020 or tag != oldtag or index != expected:
            self.errors['assembly'] += 1
            self.pending.pop(rid, None)
            return None
        block.extend(data[3:])
        self.pending[rid] = (tag, index + 1, block, started)
        if index + 1 < count:
            return None
        self.pending.pop(rid)
        if any(block[total:]) or zlib.crc32(block[:total-4]) != struct.unpack_from('<I', block, total-4)[0]:
            self.errors['crc_padding'] += 1
            return None
        major, k, length, boot, seq, capture, epoch, config = struct.unpack_from('<BBHQIQII', block)
        if major != 2 or k != kind or length != n or (seq & 65535) != tag or not boot:
            self.errors['header'] += 1
            return None
        generation = (boot, epoch, config)
        last = self.last.get(rid)
        if last and generation == last[0]:
            distance = (seq - last[1]) & 0xffffffff
            if not 0 < distance < 0x80000000 or capture <= last[2]:
                self.errors['sequence_or_time'] += 1
                return None
            self.gaps[rid] += distance - 1
        elif last:
            self.errors['generation_changed'] += 1
        self.last[rid] = (generation, seq, capture)
        p = block[32:32+n]
        if kind == 1:
            x, y, yaw, vx, vy, w, flags, valid = struct.unpack('<iiiiiiII', p)
            value = dict(x_mm=x/10, y_mm=y/10, yaw_deg=yaw/1000, vx_mps=vx/1000, vy_mps=vy/1000, yaw_degps=w/1000, flags=flags, validity=valid)
        elif kind == 2:
            v = struct.unpack('<iiiiiihHI', p)
            value = dict(gyro_degps=[x/1e6*180/math.pi for x in v[:3]], accel_mps2=[x/1e6 for x in v[3:6]], temperature_c=v[6]/100, frame=v[7], validity=v[8])
        elif kind == 3:
            status, errors, mv, temp, dropped = struct.unpack('<IIHhI', p)
            value = dict(status=status, errors=errors, voltage_mv=None if mv == 65535 else mv, temperature_c=None if temp == -32768 else temp/100, dropped=dropped)
        elif kind == 5:
            value = dict(counts=list(struct.unpack('<qqq', p)))
        elif kind == 7:
            v = struct.unpack('<7h3HI', p)
            value = dict(temperature_raw=v[0], accel_raw=list(v[1:4]), gyro_raw=list(v[4:7]),
                         gyro_full_scale_degps=v[7], accel_full_scale_g=v[8], validity=v[9], imu_sequence=v[10])
        else:
            flags, dt, rejected, residual, bias, stationary = struct.unpack('<IIIiiI', p)
            value = dict(flags=flags, max_dt_us=dt, rejected=rejected, residual_degps=None if residual == -2147483648 else residual/1e6*180/math.pi, bias_degps=None if bias == -2147483648 else bias/1e6*180/math.pi, stationary_samples=stationary)
        self.samples[rid] += 1
        self.latest[rid] = value
        return dict(id=hex(rid), boot=boot, sequence=seq, capture_us=capture, frame_epoch=epoch, config_revision=config, host_s=host_s,
                    first_fragment_host_s=started, value=value)

    def summary(self):
        return dict(samples={hex(k): v for k, v in self.samples.items()}, sequence_gaps={hex(k): v for k, v in self.gaps.items()}, errors=dict(self.errors), ident=self.ident, latest={hex(k): v for k,v in self.latest.items()})
