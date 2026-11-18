import unittest
import numpy as np
from compare_actual_motion import fit_offset


class Alignment(unittest.TestCase):
    def test_known_offset_without_scale_fit(self):
        imu=np.arange(0,10,.02)
        rate=np.sin(imu*2.3)+.3*np.sin(imu*4.1)
        motor=imu+100.123
        found,error=fit_offset(motor,rate,imu,rate,100.05,100.2)
        self.assertAlmostEqual(found,100.123,places=5)
        self.assertLess(error,1e-5)


if __name__=='__main__':unittest.main()
