import math
import unittest
import numpy as np
from fusion_replay import causal_gyro_angle,fixture_offset,reference_pose,integrate_pose,increments


class Replay(unittest.TestCase):
    def test_gyro_does_not_use_future_sample(self):
        result=causal_gyro_angle(np.array([0,.02,.04]),np.array([0.,0.,100.]),np.array([0.,.03,.04]))
        self.assertEqual(result[1],0)
        self.assertAlmostEqual(result[2],1)

    def test_rigid_fixture_pose_at_multiple_mount_angles(self):
        for phi in (0,math.pi/6,math.pi/2):
            q=fixture_offset(.4,phi)
            d=np.full(100,.01);dx=-q[1]*d;dy=q[0]*d
            pose=integrate_pose(dx-.08*d,dx+.08*d,dy+.2*d,d)
            expected=reference_pose(np.r_[0.,np.cumsum(d)],q)
            np.testing.assert_allclose(pose,expected,atol=1e-12)

    def test_fusion_changes_lateral_rotation_correction_consistently(self):
        d=np.full(100,.01)
        correct=integrate_pose(-.08*d,.08*d,.4*d,d)
        biased=integrate_pose(-.08*d,.08*d,.4*d,.9*d)
        self.assertGreater(np.linalg.norm(correct[-1,:2]-biased[-1,:2]),.005)

    def test_gate_ignores_bad_wheel_increment(self):
        t=np.arange(101)*.02;gyro=t.copy();wheel=t.copy();wheel[30:]-=.02
        blended=increments(t,wheel,gyro,'blend',.5)
        gated=increments(t,wheel,gyro,'gated',.5)
        self.assertLess(abs(gated.sum()-2),abs(blended.sum()-2))


if __name__=='__main__':unittest.main()
