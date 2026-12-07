"""Datasheet vectors for diagnostic INA conversion (no hardware I/O)."""
import unittest
from teensy_monitor import decode_power_read


class PowerConversionTest(unittest.TestCase):
    def sample(self, die, shunt, bus, config=0):
        return dict(type="power_read", read_ok=True, manufacturer_id=0x5449,
                    device_id=(die << 4) | 1, adc_config_raw=0xFB68,
                    config_raw=config, shunt_raw=shunt, bus_raw=bus)

    def test_ina228_48v_and_nominal_shunt(self):
        value = decode_power_read(self.sample(0x228, 311040 << 4, 245760 << 4))
        self.assertAlmostEqual(value["voltage_v"], 48.0)
        self.assertAlmostEqual(value["current_a"], 486.0)

    def test_ina238_48v_and_nominal_shunt(self):
        value = decode_power_read(self.sample(0x238, 19440, 15360))
        self.assertAlmostEqual(value["voltage_v"], 48.0)
        self.assertAlmostEqual(value["current_a"], 486.0)

    def test_negative_shunt_and_small_range(self):
        for die, shunt in ((0x228, 0xFFFFF0), (0x238, 0xFFFF)):
            normal = decode_power_read(self.sample(die, shunt, 0))
            small = decode_power_read(self.sample(die, shunt, 0, 0x10))
            self.assertLess(normal["current_a"], 0)
            self.assertAlmostEqual(normal["current_a"], small["current_a"] * 4)

    def test_invalid_or_inactive_adc(self):
        for field, value in (("read_ok", False), ("device_id", 0),
                             ("manufacturer_id", 0), ("adc_config_raw", 0)):
            sample = self.sample(0x228, 0, 0)
            sample[field] = value
            result = decode_power_read(sample)
            self.assertFalse(result["valid"])
            self.assertIsNone(result["current_a"])


if __name__ == "__main__":
    unittest.main()
