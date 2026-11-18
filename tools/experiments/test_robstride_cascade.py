import unittest
from robstride_cascade import velocity_target,read_u32,stage_limits
import struct

class CascadeTests(unittest.TestCase):
    def test_fast_stages_keep_shorter_watchdog_and_bounded_reference(self):
        limits,ref,ticks,error,duration=stage_limits('0.5')
        self.assertEqual((limits,ref,ticks),((25,28,.65,1.2,2.4),.5,2000))
        self.assertEqual((error,duration),(2.,.1))
        self.assertEqual(stage_limits('1.0')[1:3],(1.,1000))
        self.assertEqual(stage_limits('wide45-1.25')[:3],((45,48,1.4,4.,6.),1.25,1000))
        self.assertEqual(stage_limits(None,True)[0],(25,28,.4,.8,1.5))
        with self.assertRaises(ValueError):stage_limits('2.0')
    def test_feedforward_and_position_correction(self):
        v,raw=velocity_target(.1,.02,.09,3.,.1,.05,1.,.02)
        self.assertAlmostEqual(v,.05);self.assertAlmostEqual(raw,.05)
    def test_speed_and_acceleration_limits(self):
        v,raw=velocity_target(1.,0.,0.,3.,.1,0.,.1,.02)
        self.assertEqual(v,.002);self.assertEqual(raw,3.)
    def test_u32_not_truncated_to_mode_byte(self):
        class Bus:
            def exchange(self,*args):return struct.pack('<HHI',0x7028,0,4000)
        self.assertEqual(read_u32(Bus(),0x7028),4000)
    def test_bad_clock_and_nan_rejected(self):
        for dt in [0.,.2,float('nan')]:
            with self.assertRaises(ValueError):velocity_target(0.,0.,0.,3.,.1,0.,.1,dt)

if __name__=='__main__':unittest.main()
