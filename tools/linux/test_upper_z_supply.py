import json
import unittest

from upper_z_supply import SupplyFault, SupplyGuard


def battery(n, amps=(600,30), volts=(23910,22840)):
    return dict(battery_v=1, ms=n*100, battery=[
        dict(port=p, valid=True, status="OK", age_ms=40, samples=n,
             voltage_mv=v, current_ma=a)
        for p,a,v in zip(("J511","J512"), amps, volts)])


class Link:
    def __init__(self):
        self.buf = bytearray()
        self.requests = []

    def reset_input_buffer(self):
        self.buf.clear()

    def push(self, data):
        self.buf.extend(json.dumps(data).encode()+b"\n")

    def idle(self, motor=0):
        self.push(dict(monitor=2,port="idle",motor_en=motor,usb_fault_n=1,estop_n=0))

    @property
    def in_waiting(self):
        return len(self.buf)

    def read(self, n):
        chunk = self.buf[:n]
        del self.buf[:n]
        return chunk

    def write(self, data):
        self.requests.append(data)
        return len(data)


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.link = Link()
        self.guard = SupplyGuard(self.link, lambda: self.now)
        self.link.idle()
        for i in range(1,4):
            self.now = i*.1
            self.link.push(battery(i))
            self.assertEqual(self.guard.check(warming=True),i==3)

    def test_capture_and_latch(self):
        self.link.push(battery(4,(25275,39)))
        self.link.push(battery(5))
        with self.assertRaisesRegex(SupplyFault, "25275"):
            self.guard.check()
        with self.assertRaisesRegex(SupplyFault, "latched"):
            self.guard.check()
        self.assertEqual(set(self.link.requests),{b"battery\n"})

    def test_opposite_signs(self):
        self.link.push(battery(4,(-4500,3501)))
        with self.assertRaises(SupplyFault):
            self.guard.check()

    def test_no_report(self):
        self.now += .26
        self.link.push(battery(4))
        with self.assertRaisesRegex(SupplyFault, "stale report"):
            self.guard.check()

    def test_one_sensor_frozen(self):
        for i in range(4,8):
            self.now += .10
            d = battery(i)
            d["battery"][0]["samples"] = 3
            self.link.push(d)
            if i<7:
                self.guard.check()
        with self.assertRaisesRegex(SupplyFault, "stale sample"):
            self.guard.check()

    def test_invalid_pair(self):
        self.link.push(dict(battery_v=1, battery=[]))
        with self.assertRaises(SupplyFault):
            self.guard.check()

    def test_corrupt_value(self):
        self.link.push(battery(4,(float('nan'),0)))
        with self.assertRaises(SupplyFault):
            self.guard.check()

    def test_drop(self):
        self.link.push(battery(4,volts=(22500,22840)))
        with self.assertRaisesRegex(SupplyFault, "drop"):
            self.guard.check()

    def test_contact_close_not_allowed(self):
        self.link.idle(1)
        with self.assertRaises(SupplyFault):
            self.guard.check()
