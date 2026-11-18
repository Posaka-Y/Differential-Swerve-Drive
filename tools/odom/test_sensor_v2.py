import struct
import unittest
import zlib
import math
from sensor_v2 import Decoder


def frames(seq=1, boot=1, capture=10000, corrupt=False):
    b = struct.pack('<BBHQIQII', 2, 5, 24, boot, seq, capture, 1, 1) + struct.pack('<qqq', -100, 200, -300)
    b += struct.pack('<I', zlib.crc32(b))
    if corrupt:
        b = b[:33] + bytes([b[33] ^ 1]) + b[34:]
    return [struct.pack('<HB', seq & 65535, i) + b[i*5:i*5+5].ljust(5, b'\0') for i in range((len(b)+4)//5)]


def sample(decoder, **kw):
    value = None
    for i, f in enumerate(frames(**kw)):
        value = decoder.feed(0x344, f, kw.get('capture', 10000)/1e6 + i*.0001)
    return value


class SensorV2(unittest.TestCase):
    def test_bit_exact_raw_imu_extremes(self):
        d=Decoder();values=(-32768,32767,-1,0,1,-32768,32767,2000,16,127,0xffffffff)
        b=struct.pack('<BBHQIQII',2,7,24,1,1,20000,1,3)+struct.pack('<7h3HI',*values)
        b+=struct.pack('<I',zlib.crc32(b));record=None
        for i in range((len(b)+4)//5):
            record=d.feed(0x364,struct.pack('<HB',1,i)+b[i*5:i*5+5].ljust(5,b'\0'),i*.0001)
        self.assertEqual(record['value']['temperature_raw'],-32768)
        self.assertEqual(record['value']['accel_raw'],[32767,-1,0])
        self.assertEqual(record['value']['gyro_raw'],[1,-32768,32767])
        self.assertEqual(record['value']['imu_sequence'],0xffffffff)

    def test_imu_units_and_ident_little_endian(self):
        d = Decoder()
        payload = struct.pack('<iiiiiihHI', 1000000,-1000000,0,0,0,9806650,2500,1,127)
        b = struct.pack('<BBHQIQII',2,2,32,1,1,10000,1,1)+payload
        b += struct.pack('<I',zlib.crc32(b))
        value = None
        for i in range((len(b)+4)//5):
            value = d.feed(0x314,struct.pack('<HB',1,i)+b[i*5:i*5+5].ljust(5,b'\0'),i*.0001)
        self.assertAlmostEqual(value['value']['gyro_degps'][0],180/math.pi)
        self.assertAlmostEqual(value['value']['gyro_degps'][1],-180/math.pi)
        self.assertAlmostEqual(value['value']['accel_mps2'][2],9.80665)
        self.assertEqual(value['value']['temperature_c'],25)
        d.feed(0x6c4,struct.pack('<I4B',0xc05fd9b1,2,1,0x47,0),0)
        self.assertEqual(d.ident['build'],'c05fd9b1')

    def test_signed_counts_and_crc(self):
        d = Decoder()
        self.assertEqual(sample(d)['value']['counts'], [-100, 200, -300])
        self.assertIsNone(sample(d, seq=2, capture=20000, corrupt=True))
        self.assertEqual(d.errors['crc_padding'], 1)

    def test_sequence_gap_and_boot(self):
        d = Decoder()
        sample(d)
        sample(d, seq=3, capture=20000)
        self.assertEqual(d.gaps[0x344], 1)
        self.assertIsNotNone(sample(d, seq=1, boot=2, capture=100))
        self.assertEqual(d.errors['generation_changed'], 1)

    def test_late_and_missing_fragments(self):
        d = Decoder()
        f = frames()
        d.feed(0x344, f[0], 0)
        self.assertIsNone(d.feed(0x344, f[1], .021))
        self.assertEqual(d.errors['assembly'], 1)
        self.assertIsNone(d.feed(0x344, f[2], .022))

    def test_duplicate_and_u32_wrap(self):
        d = Decoder()
        sample(d, seq=0xffffffff)
        self.assertIsNotNone(sample(d, seq=0, capture=20000))
        self.assertIsNone(sample(d, seq=0, capture=20000))
        self.assertEqual(d.errors['sequence_or_time'], 1)


if __name__ == '__main__':
    unittest.main()
