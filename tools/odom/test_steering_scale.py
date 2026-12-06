import unittest

import numpy as np

from steering_scale import steering_scale_observations


class SteeringScaleTest(unittest.TestCase):
    def test_turning_levers_signs_and_capture_alignment(self):
        # Translate along the midpoint heading of each 100 ms interval.
        t = np.arange(31)*.01
        pivots = np.array([[.2,.1],[-.2,.1],[0.,-.25]])
        angular = .4
        vx, vy = 1.8, -1.4
        j4_speed = vy+.2*angular
        measured = j4_speed*.98-.2*angular
        direction = np.arctan2(vy+angular*pivots[:,0], vx-angular*pivots[:,1])
        steer = np.tile(direction, (len(t),1))
        mid = (np.arange(3)+.5)*.1*angular
        steps = .1*np.stack([vx*np.cos(mid)-measured*np.sin(mid),
                             vx*np.sin(mid)+measured*np.cos(mid)],axis=1)
        ends = t[::10]
        pose = np.column_stack((np.vstack([np.zeros(2),steps.cumsum(axis=0)]),ends*angular))
        dense = np.stack([np.interp(t,ends,v) for v in pose.T],axis=1)
        def run(mask, angles=steer):
            return steering_scale_observations(t, dense, t+.005, t[mask], angles[mask],
                                               t[mask]+.023, pivots)
        rows = run(np.ones(len(t),bool))
        np.testing.assert_allclose(rows[:,0], ends[1:])
        np.testing.assert_allclose(rows[:,1], ends[1:]+.023)
        np.testing.assert_allclose(rows[:,2], 1/.98-1, atol=1e-12)
        # Offsetting all three measured angles changes the scale residual by the reported derivative.
        shifted = run(np.ones(len(t),bool), steer+1e-6)
        np.testing.assert_allclose((shifted[:,2]-rows[:,2])/1e-6, rows[:,3], rtol=.08)
        keep = (t < .13) | (t > .18)
        np.testing.assert_allclose(run(keep), rows[[0,2]])
        steer[:,0] += .1
        self.assertEqual(len(run(np.ones(len(t),bool))), 0)

    def test_signed_rolling_speed_and_radius_sensitivity(self):
        t = np.arange(21)*.01
        # Reversing wheel speed and turning the azimuth by pi describes the same motion.
        angles = np.tile([np.pi/4, -3*np.pi/4, np.pi/4], (len(t), 1))
        speeds = np.tile(np.array([1.,-1.,1.])*2*np.sqrt(2), (len(t), 1))
        pose = np.column_stack((2*t,1.96*t,np.zeros_like(t)))
        def measure(a, v):
            return steering_scale_observations(t, pose, t, t, a, t+.02, np.zeros((3,2)), wheel_speed_mps=v)
        rows = measure(angles, speeds)
        np.testing.assert_allclose(rows[:,2], 2/1.96-1)
        np.testing.assert_allclose(rows[:,3], 0., atol=1e-12)
        scaled = measure(angles, speeds*1.0001)
        np.testing.assert_allclose((scaled[:,2]-rows[:,2])/.0001, rows[:,4], atol=1e-10)
        self.assertEqual(measure(angles*0.,speeds).shape, (0,5))
        straight_left = np.full_like(angles, np.pi/2)
        np.testing.assert_allclose(measure(straight_left, np.full_like(speeds,2.))[:,2], 2/1.96-1)
        with self.assertRaisesRegex(ValueError, 'signed wheel speeds'):
            measure(angles, speeds[:-1])

    def test_inertial_substitution_is_causal_and_restarts_after_a_gap(self):
        t = np.arange(201)*.01
        imu_t = t[::2]
        pose = np.column_stack((2*t, 1.96*t, t*0))
        angle = np.full((len(t),3), np.pi/4)
        speeds = np.full_like(angle, 2*np.sqrt(2))
        speeds[(t>=1.31)&(t<=1.69)] *= 1.02
        def observe(mask, stop, delay):
            used = []
            ticks = t<=stop
            samples = imu_t[mask & (imu_t<=stop)]
            rows = steering_scale_observations(t[ticks],pose[ticks],t[ticks],t[ticks],angle[ticks],
                        t[ticks]+.01,np.zeros((3,2)),wheel_speed_mps=speeds[ticks],
                        imu_samples=(samples,np.zeros((len(samples),2)),samples+delay),inertial_window_ends=used)
            return rows, np.asarray(used)
        valid = np.ones(len(imu_t),bool)
        rows, used = observe(valid, 2., .04)
        i = np.flatnonzero(np.isclose(rows[:,0],1.5)).item()
        self.assertTrue(np.isclose(used,1.5).any())
        np.testing.assert_allclose(rows[i,1:],[1.54,2/1.96-1,0.,4/1.96],atol=1e-12)
        prefix, _ = observe(valid,1.6,.04)
        np.testing.assert_allclose(prefix, rows[rows[:,0]<=1.6+1e-9])
        for mask,delay in ((~((imu_t>1.27)&(imu_t<1.39)),.04),(valid,.15)):
            without, used = observe(mask,2.,delay)
            self.assertFalse(np.isclose(used,1.5).any())
            self.assertFalse(np.isclose(without[:,0],1.5).any())

    def test_steering_and_speed_agreement_survives_a_bad_inertial_estimate(self):
        t = np.arange(201)*.01
        imu_t = t[::2]
        pose = np.column_stack((2*t,1.96*t,0*t))
        angle = np.full((len(t),3), np.pi/4)
        speeds = np.full_like(angle,2*np.sqrt(2))
        accel = np.zeros((len(imu_t),2))
        accel[imu_t>1.3,1] = 1.5
        accepted = []
        rows = steering_scale_observations(t,pose,t,t,angle,t,np.zeros((3,2)),
                    wheel_speed_mps=speeds,imu_samples=(imu_t,accel,imu_t+.04),inertial_window_ends=accepted)
        self.assertEqual(accepted,[])
        self.assertEqual(len(rows),20)
        np.testing.assert_allclose(rows[:,1],rows[:,0])
        np.testing.assert_allclose(rows[:,2],2/1.96-1)

    def test_imu_interval_mean_uses_mapped_yaw_and_latest_required_receipt(self):
        from tools.odom.wheel_inertial_reference import _window_displacements
        imu_t = np.arange(11)*.02
        odom_t = np.arange(6)*.04
        pose = np.zeros((len(odom_t),3))
        pose[:,2] = np.pi/2
        ready = odom_t.copy()
        ready[3] = .17  # Needed to resolve yaw at the midpoint of the last interval before .1 s.
        accel = np.tile([2.,0.], (len(imu_t),1))
        windows = _window_displacements(odom_t,pose,ready,imu_t,accel,imu_t+.015)
        np.testing.assert_allclose(windows[0][0], [0.,.01], atol=1e-12)
        np.testing.assert_allclose(windows[1][0], [0.,.03], atol=1e-12)
        self.assertAlmostEqual(windows[0][1], .17)

    def test_empty_stream_and_invalid_receipt(self):
        t = np.arange(2)*.01
        zeros = np.zeros((2,3))
        args = (t, zeros, t, t[:0], zeros[:0], t[:0], np.zeros((3,2)))
        self.assertEqual(steering_scale_observations(*args).shape, (0,4))
        with self.assertRaisesRegex(ValueError,'receipt'):
            steering_scale_observations(t,zeros,t-.1,*args[3:])
