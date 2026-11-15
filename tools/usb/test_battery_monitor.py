import unittest
from battery_monitor import validate_state


class BatteryProtocolTest(unittest.TestCase):
    def sample(self):
        return dict(motor_en=0, output_permitted=False, selftest=0, can_enabled=False,
                    sensors=[dict(address=a, valid=True, status="OK", read_age_ms=200,
                                  voltage_v=24., current_a=-1., power_w=-24.) for a in (0x45, 0x44)])

    def test_signed_and_zero_voltage(self):
        s=self.sample();s["sensors"][1].update(voltage_v=0.,current_a=0.,power_w=0.)
        self.assertEqual(len(validate_state(s)),2)

    def test_missing_sensor_is_not_zero_current(self):
        s=self.sample();s["sensors"][1].update(valid=False,status="I2C_READ_FAILED",
                                             voltage_v=None,current_a=None,power_w=None)
        validate_state(s)
        s["sensors"][1]["current_a"]=0
        with self.assertRaises(ValueError):validate_state(s)

    def test_bad_capabilities_and_selftest(self):
        for field,value in (("motor_en",1),("output_permitted",True),("selftest",1),("can_enabled",True)):
            s=self.sample();s[field]=value
            with self.assertRaises(ValueError):validate_state(s)

    def test_duplicate_stale_nonfinite_and_missing_values(self):
        for changes in (dict(address=0x45),dict(read_age_ms=1001),dict(voltage_v=float("nan")),
                        dict(current_a=None),dict(status="STALE"),dict(voltage_v=86)):
            s=self.sample();s["sensors"][1].update(changes)
            with self.assertRaises(ValueError):validate_state(s)


if __name__ == "__main__":unittest.main()
