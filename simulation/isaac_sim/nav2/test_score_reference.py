"""Timing checks for independent map-frame marker scoring."""
import unittest

import numpy as np

from score_reference import paired_center_track, score_reference


class ReferenceTimingTest(unittest.TestCase):
    def setUp(self):
        self.t = np.arange(11) * .01
        # Forward motion in odom maps to +Y after the jig's 90-degree rotation.
        path = np.column_stack((4.273 * self.t, np.zeros((len(self.t), 2))))
        self.data = dict(odom_series=path, odom_host_capture=self.t,
                         odom_host_receipt=self.t, scan_host_ready=np.array([.065]),
                         enabled=[True], odom=path[[3]], seed=np.array([2., 1., np.pi/2]))
        self.corrected = np.array([[2., 1. + path[3, 0], np.pi/2]])
        self.ref = np.column_stack((self.t, np.full(len(path), 2.05), 1.15 + path[:, 0]))

    def score(self, ref):
        return score_reference(self.data, dict(amcl=self.corrected), ref,
                               [.15, -.05], .010, .012)

    def test_off_center_marker_pair_rotates_about_stationary_chassis_center(self):
        rows = []
        for t, points in [(1., [(3.,4.1),(3.,4.6)]), (2., [(2.9,4.),(2.4,4.)])]:
            for marker, (x,y) in zip('AB',points):
                rows.append(dict(host_s=t, marker=marker, map_x_m=x, map_y_m=y))
        rows.append(dict(host_s=1.5,marker='B',map_x_m=3.,map_y_m=4.))
        # A/B lie on body Y; map heading changes by 90 degrees.
        coords = [0.,.1,0.,.6]
        track,bounds,missing = paired_center_track(rows[::-1],coords,[.5,.3,4.3],[.4,.02])
        np.testing.assert_allclose(track, [[1.,3.,4.],[2.,3.,4.]])
        self.assertEqual(missing,1)
        self.assertGreater(bounds[0],.9)
        self.assertEqual(bounds[1:],(.3,4.3))
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            paired_center_track(rows+[rows[0]],coords)
        with self.assertRaisesRegex(ValueError,'separation'):
            paired_center_track(rows,[0.,.1,0.,.7],[.5,.3,4.3],[.4,.02])

    def test_heading_error_can_hide_center_error_at_single_marker(self):
        tip = np.array([.5,0.])
        angle = np.deg2rad(3.)
        rotated_tip = .5*np.array([np.cos(angle),np.sin(angle)])
        # Rotate the estimated chassis about marker B, keeping B in exactly the right place.
        data = dict(self.data, seed=np.r_[tip-rotated_tip,angle],
                    odom_series=np.zeros_like(self.data['odom_series']),enabled=[False])
        rows = [dict(host_s=t,marker=m,map_x_m=x,map_y_m=0.)
                for t in self.t for m,x in [('A',0.),('B',.5)]]
        center,_,_ = paired_center_track(rows,[0.,0.,.5,0.])
        def score(track, marker):
            return score_reference(data,dict(amcl=self.corrected),track,marker,0.,.012,
                                   at_reference_times=True)['peak_mm']
        self.assertAlmostEqual(score(np.array(center)+[0.,.5,0.],tip),0.)
        self.assertAlmostEqual(score(center,[0.,0.]),1000*np.sin(angle/2))

    def test_j4_scale_only_projects_after_anchor_receipt(self):
        path = np.column_stack((self.t*0, self.t, self.t*0))
        data = dict(self.data, seed=np.zeros(3), odom_series=path, odom=path[[3]], t=self.t[[3]])
        tau, scale = .5, .02
        after = self.t >= .075
        ref = path[:, :2].copy()
        ref[after, 1] += scale*tau*(1.-np.exp(-(self.t[after]-.03)/tau))
        replay = dict(amcl=path[[3]], j4_scale=[scale], j4_scale_lifetime_s=tau)
        score = score_reference(data, replay, np.column_stack((self.t, ref)), [0.,0.], .01, .02)
        self.assertLess(score['peak_mm'], 1e-8)

    def test_clock_offset_at_full_speed(self):
        self.assertLess(self.score(self.ref)['peak_mm'], 1e-8)
        self.ref[:, 0] += .005
        result = self.score(self.ref)
        self.assertEqual(result['scored'], 10)
        self.assertAlmostEqual(result['peak_mm'], 21.365)
        self.assertEqual(result['over_20mm_samples'], 10)

    def test_accelerating_across_loss_at_reference_times(self):
        # Five frames are lost after 40 ms. The 100 ms frame arrives at 105 ms.
        t=np.array([0., .01, .02, .03, .04, .10])
        pose=np.column_stack((4*t*t, np.zeros((len(t), 2))))
        data=dict(self.data, odom_series=pose, odom_host_capture=t,
                  odom_host_receipt=t+.005, enabled=[False], seed=np.zeros(3))
        times=np.arange(45,105)*.001
        reference=np.column_stack((times,4*times*times,np.zeros(len(times))))
        # A corrupted future frame must not influence earlier predictions.
        pose[-1,0]=100.
        result=score_reference(data,dict(amcl=self.corrected),reference,
                               [0.,0.],0.,.01,at_reference_times=True)
        self.assertEqual(result['scored'],60)
        self.assertAlmostEqual(result['max_scored_odom_age_ms'],64.)
        peak=result['peak_timing']
        self.assertAlmostEqual(peak['odom_capture_to_receipt_ms'],5.)
        self.assertAlmostEqual(peak['odom_since_receipt_ms']+5.,peak['odom_age_ms'])
        self.assertLess(result['peak_mm'],1e-8)

    def test_first_frame_after_gap_uses_only_fresh_velocity(self):
        capture = np.array([0., .02, .08, .10])
        # The large change over the missing frames cannot supply current velocity.
        poses = np.array([[0.,0.,0.], [.01,0.,0.], [.5,0.,0.], [.54,0.,0.]])
        data = dict(self.data, odom_series=poses, odom_host_capture=capture,
                    odom_host_receipt=capture+.01, enabled=[False], seed=np.zeros(3))
        times = np.array([.09, .095, .10])
        for velocity in (None, 2.):
            if velocity is not None:
                data['odom_body_twist'] = np.tile([velocity,0.,0.], (len(poses),1))
            truth = np.column_stack((times,.5+(velocity or 0.)*(times-.08),np.zeros(3)))
            result = score_reference(data,dict(amcl=self.corrected),truth,[0.,0.],0.,.012,
                                     at_reference_times=True)
            self.assertEqual(result['scored'],3)
            self.assertLess(result['peak_mm'],1e-8)

    def test_receipt_after_gap_does_not_extrapolate_across_loss(self):
        capture = np.array([0., .01, .07])
        receipt = capture + .01
        data = dict(self.data, seed=np.zeros(3), enabled=[False], odom_host_capture=capture,
                    odom_host_receipt=receipt, odom_series=np.array([[0.,0.,0.],[0.,0.,0.],[1.,0.,0.]]))
        for velocity in (None, 2.):
            if velocity is not None:
                data['odom_body_twist'] = np.tile([velocity,0.,0.], (3,1))
            ref = np.column_stack((receipt, [0.,0.,1.+.01*(velocity or 0.)], np.zeros(3)))
            self.assertAlmostEqual(score_reference(data, dict(amcl=self.corrected), ref,
                                                   [0.,0.],0.,.02)['peak_mm'], 0.)

    def test_stale_predictions_are_reported_as_unscored(self):
        capture = np.array([0., .01, .25])
        data = dict(self.data, seed=np.zeros(3), enabled=[False], odom_host_capture=capture,
                    odom_host_receipt=capture, odom_series=np.zeros((3,3)))
        times = np.array([.01,.11,.111,.249,.25])
        ref = np.column_stack((times,np.zeros((len(times),2))))
        score = score_reference(data, dict(amcl=self.corrected), ref,[0.,0.],0.,.02,
                                at_reference_times=True)
        self.assertEqual(score['scored'],3)
        self.assertEqual(score['skipped_queries'],dict(stale_odom=2,future_odom=0,missing_reference=0))
        self.assertEqual(score['scored']+sum(score['skipped_queries'].values()),score['query_count'])

    def test_invalid_timing_cannot_produce_a_score(self):
        for key in ('odom_host_capture','odom_host_receipt','scan_host_ready'):
            data = dict(self.data)
            data[key] = data[key].copy()
            data[key][-1] = np.nan
            with self.subTest(key=key), self.assertRaisesRegex(ValueError,'finite'):
                score_reference(data, dict(amcl=self.corrected), self.ref, [0.,0.],0.,.02)

    def test_overrun_reports_only_arrived_and_supported_scans(self):
        data=dict(self.data, enabled=[True,True], odom=self.data['odom'].repeat(2,axis=0),
                  t=np.array([.03,.05]), scan_host_ready=np.array([.065,.075]))
        corrected=self.corrected.repeat(2,axis=0)
        corrected[:,0]+=.03
        ref=self.ref.copy()
        ref[-1,1]-=.01
        result=score_reference(data,dict(amcl=corrected,supported_axes=[1,0]),ref,
                               [.15,-.05],.01,.012)
        self.assertAlmostEqual(result['first_over_20mm']['host_s'],.08)
        peak=result['peak_timing']
        self.assertAlmostEqual(peak['host_s'],.10)
        self.assertAlmostEqual(peak['odom_age_ms'],0.)
        self.assertAlmostEqual(peak['last_timber_match']['ready_host_s'],.075)
        self.assertAlmostEqual(peak['last_timber_match']['age_ms'],70.)

    def test_reference_bounds_include_sync_and_interpolation_at_each_query(self):
        shifted = self.ref.copy()
        shifted[:, 1] += .018
        kwargs = dict(reference_bounds=(.5, 1., 4.3))
        direct = score_reference(self.data, dict(amcl=self.corrected), shifted,
                                 [.15, -.05], .01, .03, at_reference_times=True, **kwargs)
        bounds = direct['sampled_marker_bounds']
        self.assertAlmostEqual(bounds['peak_lower_mm'], 13.2)
        self.assertAlmostEqual(bounds['peak_upper_mm'], 22.8)
        self.assertEqual(bounds['status'], 'unresolved')
        gaps = score_reference(self.data, dict(amcl=self.corrected), shifted[::2],
                               [.15, -.05], .01, .03, **kwargs)['sampled_marker_bounds']
        self.assertAlmostEqual(gaps['peak_upper_mm'], 65.8)
        self.assertAlmostEqual(gaps['peak_lower_mm'], 13.2)

    def test_late_scan_and_missing_reference(self):
        self.corrected[0, 0] += .03
        result = self.score(np.delete(self.ref, 5, axis=0))
        self.assertEqual(result['scored'], 10)
        # Scan becomes usable at 75 ms. Only receipts at 80, 90 and 100 ms see it.
        self.assertEqual(result['over_20mm_samples'], 3)
        self.assertAlmostEqual(result['max_scored_spacing_including_edges_s'], .02)


if __name__ == '__main__':
    unittest.main()
