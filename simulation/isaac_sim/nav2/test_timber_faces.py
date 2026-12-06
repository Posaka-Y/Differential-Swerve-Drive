import unittest

import numpy as np

from high_speed_timing import ANGLES
from timber_faces import TimberFaces, j4_scale_offset, join_wall_segments


class TimberFaceTest(unittest.TestCase):
    def test_match_uses_each_scans_deskewed_bearings(self):
        angles = np.linspace(-.35, .35, 81)
        model = TimberFaces([[2., -1., 2., 1.]], angles)
        bearings = np.vstack((angles+.003, angles-.003))
        data = dict(odom=np.zeros((2,3)), seed=np.zeros(3), t=[0.,.05],
                    ranges=2./np.cos(bearings), laser=np.zeros(3), enabled=[True,True])
        exact = model.replay(data, beam_bearings=bearings)
        self.assertTrue(all(exact['heading_observed']))
        np.testing.assert_allclose(exact['amcl'], 0., atol=1e-12)
        self.assertGreater(abs(model.replay(data)['amcl'][0][2]), .002)
        for bad in (bearings[:, :-1], bearings*np.nan):
            with self.assertRaisesRegex(ValueError, 'bearing'):
                model.replay(data, beam_bearings=bad)

    def test_steering_observation_is_applied_once_after_receipt(self):
        t = np.arange(6)*.05
        model = TimberFaces([[2.,-1.,2.,1.]], [0.])
        data = dict(t=t, odom=np.zeros((len(t),3)), seed=np.zeros(3), ranges=[[np.inf]]*len(t),
                    enabled=[False]*len(t),laser=np.zeros(3))
        def replay(rows):
            return model.replay(data, ekf=True, j4_scale_model=(.01,.5), steering_observations=rows,
                                trace_updates=True)
        result = replay([[.05,.11,.02,2.],[.10,.25,.02,2.]])
        self.assertEqual([len(u) for u in result['updates']], [0,0,0,1,0,0])
        self.assertEqual(result['updates'][3][0]['kind'], 'steering_scale')
        self.assertGreater(result['j4_scale'][3], 0)
        self.assertGreater(result['steering_zero_error_rad'][3],0.)
        self.assertAlmostEqual(result['j4_scale'][4], result['j4_scale'][3]*np.exp(-.05/.5))
        with self.assertRaisesRegex(ValueError, 'availability'):
            replay([[.1,.05,.02,2.]])

    def test_j4_offset_includes_wheel_travel_in_wrapped_turn(self):
        start = np.array([2., 1., np.pi-.05])
        end = np.array([2., 1., -np.pi+.05])
        np.testing.assert_allclose(j4_scale_offset(start, end, .02), [0., -.2*.1*.02], atol=1e-14)

    def test_wall_normal_observes_j4_scale_and_loss_of_wall_relaxes_it(self):
        t = np.arange(1, 61) * .05
        angles = np.linspace(1.35, 1.79, 101)
        model = TimberFaces([[-5., 4., 5., 4.]], angles)
        odom = np.column_stack((0*t, .98*t, 0*t))
        ranges = (4.-t[:, None]) / np.sin(angles)
        data = dict(t=t, seed=np.zeros(3), odom=odom, ranges=ranges,
                    enabled=t<=2., laser=np.zeros(3))
        sigma, lifetime = .025, 1.
        result = model.replay(data, ekf=True, j4_scale_model=(sigma, lifetime))
        before = result['j4_scale'][39]
        self.assertGreater(before, .01)
        self.assertLess(result['j4_scale_std'][39], sigma)
        self.assertAlmostEqual(result['j4_scale'][-1], before*np.exp(-1./lifetime))
        self.assertGreater(result['j4_scale_std'][-1], result['j4_scale_std'][39])
        disabled = model.replay(dict(data, enabled=t<0), ekf=True, j4_scale_model=(sigma, lifetime))
        np.testing.assert_allclose(disabled['j4_scale'], 0.)
        np.testing.assert_allclose(disabled['j4_scale_std'], sigma)
        for params in ((0., 1.), (.01, np.nan)):
            with self.assertRaises(ValueError):
                model.replay(data, ekf=True, j4_scale_model=params)

    def test_predicted_cutoff_rejects_short_biased_returns_per_scan(self):
        angles = np.linspace(-.05, .05, 51)
        model = TimberFaces([[3.98, -1., 3.98, 1.]], angles)
        measured = 3.98 / np.cos(angles) - .045
        self.assertLess(measured.max(), 3.94)
        data = dict(odom=np.zeros((2, 3)), seed=np.zeros(3), laser=np.zeros(3),
                    ranges=[measured, measured], t=[0., .05], enabled=[True, True])
        self.assertEqual(model.replay(data)['supported_axes'][0], 1)
        gated = model.replay(data, max_expected_ranges=[3.94, 4.10])
        self.assertEqual(gated['supported_axes'], [0, 1])
        for invalid in ([3.94], [0., 4.], [4., np.nan]):
            with self.assertRaises(ValueError):
                model.replay(data, max_expected_ranges=invalid)

    def test_shuffled_reversed_pieces_recover_full_face(self):
        # The first piece is in the middle. One outer piece runs backwards.
        edges = [[2., -.1, 2., .1], [2., 1., 2., .1], [2., -1., 2., -.1]]
        merged, names = join_wall_segments(edges, ['outer/east']*3)
        np.testing.assert_array_equal(merged, [[2., -1., 2., 1.]])
        self.assertEqual(names, ['outer/east'])
        angles = np.deg2rad(np.linspace(-13, 13, 100))
        ranges = 2./np.cos(angles)
        model = TimberFaces(merged, angles)
        estimate, rank, heading = model.match(np.array([.008, 0., .003]), np.zeros(3), ranges)
        self.assertEqual(rank, 1)
        self.assertTrue(heading)
        np.testing.assert_allclose(estimate, np.zeros(3), atol=.00005)

    def test_preserve_distinct_faces_gaps_corners_and_branches(self):
        for edges, names in [
            ([[1, 0, 1, 1], [1, 1, 1, 2]], ['a', 'b']),
            ([[1, 0, 1, 1], [1, 1.001, 1, 2]], ['a', 'a']),
            ([[1, 0, 1, 1], [1, 1, 1.001, 2]], ['a', 'a']),
            ([[1, 0, 1, 1], [1, 1, 1, 2], [1, 1, 2, 1]], ['a']*3),
            ([[1, 0, 1, 1], [1, 1, 1, 2], [1, 1, 2, 1]], ['a', 'a', 'b']),
        ]:
            merged, labels = join_wall_segments(edges, names)
            np.testing.assert_array_equal(merged, edges)
            self.assertEqual(labels, names)

    def test_face_profile_corrects_only_named_face_inside_angle_band(self):
        angles=np.deg2rad(np.linspace(16,29,101))
        model=TimberFaces([[2.,-2.,2.,2.],[4.,-3.,4.,3.]],angles)
        pose=np.zeros(3)
        ranges=2./np.cos(angles)+.015
        def observed_x():
            result,rank,_=model.match(pose,pose,ranges,min_heading_info=np.inf)
            self.assertEqual(rank,1)
            return result[0]
        original=observed_x()
        self.assertGreater(abs(original),.01)
        model.use_face_range_profile(['near','far'],[15,30],{'far':.015})
        self.assertEqual(observed_x(),original)
        model.use_face_range_profile(['near','far'],[30,45],{'near':.015})
        self.assertEqual(observed_x(),original)
        model.use_face_range_profile(['near','far'],[15,30],{'near':.015})
        self.assertAlmostEqual(observed_x(),0.)
        with self.assertRaisesRegex(ValueError,'known map faces'):
            model.use_face_range_profile(['near','far'],[15,30],{'unknown':.015})

    def test_three_sparse_captures_are_used_once_and_expire(self):
        angles = np.linspace(-.12, .12, 4)
        model = TimberFaces([[.8, -.35, .8, .35]], angles)
        times = np.arange(6)*.05
        odom = np.column_stack((times*.3, times*.15, times*.1))
        data = dict(odom=odom, seed=np.zeros(3), laser=np.zeros(3), t=times,
                    ranges=(.8-odom[:, :1])/np.cos(angles+odom[:, 2:]), enabled=[True]*6)
        def run(data, window):
            return model.replay(data, ekf=True, trace_updates=True, sparse_face_window_s=window)
        self.assertEqual(model.replay(data, pair_sparse_scans=True)['supported_axes'], [0]*6)
        result = run(data, .1)
        self.assertEqual(result['supported_axes'], [0,0,1,0,0,1])
        np.testing.assert_allclose(result['amcl'], odom, atol=1e-12)
        self.assertEqual(result['updates'][2][0]['capture_count'], 3)
        self.assertAlmostEqual(result['updates'][2][0]['span_s'], .1)
        self.assertEqual(run(data, .09)['supported_axes'], [0]*6)
        self.assertEqual(run(dict(data, enabled=[True,False,True,True,True,True]), .1)['supported_axes'],
                         [0,0,0,0,1,0])

    def test_sparse_median_uncertainty_before_clipping(self):
        angles = np.linspace(-.10, .10, 8)
        model = TimberFaces([[.8, -.35, .8, .35]], angles)
        offsets = np.array([-.04, -.015, -.01, 0., .001, .003, .01, .045])
        data = dict(odom=np.zeros((2,3)), seed=np.zeros(3), laser=np.zeros(3),
                    ranges=[(.8+offsets)/np.cos(angles)]*2, t=[0., .05], enabled=[True]*2)
        result = model.replay(data, ekf=True, trace_updates=True, use_all_sparse_residuals=True)
        obs, = result['updates'][1]
        self.assertEqual((obs['matched_beams'], obs['inlier_beams']), (16, 12))
        sigma = 1.4826*np.median(abs(offsets-np.median(offsets)))
        self.assertAlmostEqual(obs['sigma'], np.hypot(.0025, 1.253*sigma/4))
        self.assertAlmostEqual(abs(obs['innovation']), abs(np.median(offsets)))
        with self.assertRaisesRegex(ValueError, 'EKF'):
            model.replay(data, use_all_sparse_residuals=True)

    def test_paired_sparse_face_is_motion_compensated_and_used_once(self):
        angles = np.linspace(-.09,.09,7)
        mount = np.array([.15,.04,.03])
        model = TimberFaces([[2.,-1.,2.,1.]], angles)
        odom = np.array([[0.,0.,0.],[.05,.02,.08],[.12,-.01,-.05]])
        from calibrate_lidar import rotation
        ranges = [(2.-p[0]-(rotation(p[2])@mount[:2])[0])/np.cos(angles+p[2]+mount[2]) for p in odom]
        data = dict(odom=odom, ranges=ranges, laser=mount, seed=np.array([.01,0.,0.]),
                    enabled=[True]*3, t=[0.,.05,.1])
        self.assertEqual(model.replay(data)['supported_axes'], [0,0,0])
        result = model.replay(data,pair_sparse_scans=True)
        self.assertEqual(result['supported_axes'], [0,1,0])
        self.assertFalse(any(result['heading_observed']))
        np.testing.assert_allclose(result['amcl'][1:],odom[1:], atol=1e-10)
        for overrides in (dict(enabled=[True,False,True]),dict(t=[0.,.06,.12])):
            result = model.replay(dict(data,**overrides),pair_sparse_scans=True)
            self.assertEqual(result['supported_axes'],[0,0,0])

    def test_update_trace_contributions_sum_to_pose_change(self):
        angles = np.linspace(-.32,.32,121)
        model = TimberFaces([[2.,-1.,2.,1.]],angles)
        seed = np.array([.01,0.,.003])
        data = dict(odom=np.zeros((2,3)), seed=seed, laser=np.zeros(3),
                    ranges=[2./np.cos(angles)]*2, t=[0.,.05], enabled=[True,False])
        plain=model.replay(data,ekf=True)
        traced=model.replay(data,ekf=True,trace_updates=True)
        np.testing.assert_array_equal(plain['amcl'], traced['amcl'])
        updates=traced['updates'][0]
        self.assertEqual([u['kind'] for u in updates],['normal','heading'])
        self.assertTrue(all(u['face_ids']==[0] and u['sigma']>0 for u in updates))
        np.testing.assert_allclose(seed+np.sum([u['delta_map'] for u in updates],axis=0),traced['amcl'][0])
        self.assertEqual(traced['updates'][1],[])

    def test_sparse_points_from_different_faces_do_not_combine(self):
        angles=np.linspace(-.1,.1,15)
        model=TimberFaces([[2.,-1.,2.,0.],[2.,0.,2.,1.]],angles)
        ranges=2./np.cos(angles)
        data=dict(odom=np.zeros((2,3)),seed=np.zeros(3),laser=np.zeros(3),
                  ranges=[np.where(angles<0,ranges,np.inf),np.where(angles>0,ranges,np.inf)],
                  t=[0.,.025],enabled=[True,True])
        self.assertEqual(model.replay(data,pair_sparse_scans=True)['supported_axes'],[0,0])

    def test_partial_returns_at_cross_member_joint(self):
        edges = [[2., -.7, 2., 0.], [2., 0., 2., .7], [2., 0., 2.5, 0.]]
        names = ['side/east', 'side/east', 'rib/end']
        angles = np.deg2rad(np.linspace(-5., 5., 100))
        ranges = 2. / np.cos(angles)
        ranges[45:55] = .3
        # Each visible patch is too narrow; pooling across the T would admit it.
        for count, expected_rank in [(2, 1), (3, 0)]:
            merged, _ = join_wall_segments(edges[:count], names[:count])
            model = TimberFaces(merged, angles)
            _, rank, _ = model.match(np.zeros(3), np.zeros(3), ranges)
            self.assertEqual(rank, expected_rank)

    def test_survey_seam_uses_both_actual_planes_and_honors_candidate_mask(self):
        # Opposite vertex orders and a 0.23 degree kink.
        edges = [[2., -.8, 2., 0.], [2.0032, .8, 2., 0.]]
        angles = np.deg2rad(np.linspace(-5., 5., 120))
        ranges = 2./(np.cos(angles)-.004*np.maximum(0., np.sin(angles)))
        ranges[57:63] = .3
        zero = np.zeros(3)
        model = TimberFaces(edges, angles)
        self.assertEqual(model.match(zero, zero, ranges)[1], 0)
        model.use_survey_seams(['wall/east']*2)
        used = []
        pose, rank, _ = model.match(zero, zero, ranges, used)
        self.assertEqual((rank, used), (1, [0, 1]))
        np.testing.assert_allclose(pose, zero, atol=1e-12)
        model.candidate[1] = False
        self.assertEqual(model.match(zero, zero, ranges)[1], 0)
        model.candidate[1] = True
        model.use_survey_seams(['wall/east', 'neighbor/east'])
        self.assertEqual(model.match(zero, zero, ranges)[1], 0)

    def test_survey_seam_preserves_branches_gaps_and_sharp_turns(self):
        pair = [[2., -.8, 2., 0.], [2., 0., 2.001, .8]]
        for edges in (pair+[[2.,0.,2.7,0.]], pair+[[1.8,0.,2.7,0.]],
                      [pair[0], [2., .001, 2.001, .8]], [pair[0], [2.,0.,2.02,.8]]):
            names = (['wall']*2 + ['rib'])[:len(edges)]
            model = TimberFaces(edges)
            model.use_survey_seams(names)
            np.testing.assert_array_equal(model.group, np.arange(len(edges)))
            np.testing.assert_array_equal(model.margin, .025)
        edges = [[2., -.8, 2., 0.], [2., 0., 2., .8], [1.8,0.,2.7,0.]]
        np.testing.assert_array_equal(join_wall_segments(edges, ['wall','wall','rib'])[0], edges)

    def test_one_wall_with_foreground(self):
        # A front wall observes X and yaw. Y remains unconstrained.
        face = TimberFaces([[2.,-2.,2.,2.]])
        ranges = 2./np.cos(ANGLES)
        ranges[ranges > 2.5] = np.inf
        ranges[350:370] = .6
        seed = np.array([.008,.012,.003])
        estimate,rank,heading = face.match(seed,np.zeros(3),ranges)
        self.assertEqual(rank,1)
        self.assertTrue(heading)
        self.assertEqual(estimate[1],seed[1])
        np.testing.assert_allclose(estimate[[0,2]],0.,atol=.00005)

    def test_translation_gain_preserves_odometry_and_heading_correction(self):
        face = TimberFaces([[2.,-2.,2.,2.]])
        ranges = 2./np.cos(ANGLES)
        ranges[ranges>2.5] = np.inf
        data = dict(seed=np.array([.01,.02,.003]), laser=np.zeros(3), t=[.1],
                    odom=[np.array([.015,0.,0.])], ranges=[ranges], enabled=[True])
        full = face.replay(data)['amcl'][0]
        held = face.replay(data,translation_gain=0.)['amcl'][0]
        partial = face.replay(data,translation_gain=.35)['amcl'][0]
        self.assertGreater(held[0],data['seed'][0]+.014)
        self.assertAlmostEqual(held[2],full[2])
        np.testing.assert_allclose(partial,held+.35*(full-held))
        with self.assertRaises(ValueError):
            face.replay(data,translation_gain=float('nan'))

    def test_ekf_one_wall_then_missing_scans(self):
        face = TimberFaces([[2.,-2.,2.,2.]])
        ranges = 2./np.cos(ANGLES)
        ranges[ranges > 2.5] = np.inf
        seed = np.array([.008,.012,.003])
        data = dict(seed=seed, laser=np.zeros(3), t=[.1,.2,.3],
                    odom=np.array([[0.,0.,0.],[.1,0.,0.],[.2,0.,0.]]),
                    ranges=[ranges,ranges,np.full_like(ranges,np.inf)], enabled=[True,False,True])
        result = face.replay(data,ekf=True)
        self.assertEqual(result['supported_axes'], [1,0,0])
        self.assertEqual(result['face_ids'], [[0],[],[]])
        first,second,third = result['amcl']
        self.assertLess(abs(first[0]),abs(seed[0]))
        self.assertEqual(first[1],seed[1])
        self.assertLess(abs(first[2]),abs(seed[2]))
        increment = .1*np.array([np.cos(first[2]),np.sin(first[2]),0.])
        np.testing.assert_allclose(second,first+increment)
        np.testing.assert_allclose(third,second+increment)
        with self.assertRaisesRegex(ValueError, 'Fixed gains'):
            face.replay(data,ekf=True,translation_gain=.35)

    def test_near_short_patch_supplies_normal_distance_only(self):
        seed = np.array([.01,.02,0.])
        for distance, expected_rank in ((.26,1), (.80,0)):
            edges = [[distance,-1.,distance,1.]]
            ranges = np.where(abs(distance*np.tan(ANGLES)) < .055, distance/np.cos(ANGLES), np.inf)
            self.assertEqual(TimberFaces(edges).match(seed,np.zeros(3),ranges)[1],0)
            model = TimberFaces(edges,short_face_position=True)
            pose,rank,heading = model.match(seed,np.zeros(3),ranges)
            self.assertEqual(rank,expected_rank)
            self.assertFalse(heading)
            if rank:
                np.testing.assert_allclose(pose,[0.,.02,0.],atol=1e-8)

    def test_predicted_face_incidence_applies_before_fit(self):
        edges = [[1., -4., 1., 4.]]
        pose = np.zeros(3)
        for low, high, expected in ((60, 70, 0), (-15, 15, 1)):
            angles = np.deg2rad(np.linspace(low, high, 80))
            ranges = 1./np.cos(angles)
            self.assertEqual(TimberFaces(edges, angles).match(pose, pose, ranges)[1], 1)
            limited = TimberFaces(edges, angles, max_incidence_deg=30.)
            self.assertEqual(limited.match(pose, pose, ranges)[1], expected)
        with self.assertRaisesRegex(ValueError, 'incidence'):
            TimberFaces(edges, max_incidence_deg=np.nan)

    def test_near_object_hides_mapped_wall(self):
        face = TimberFaces([[2.,-2.,2.,2.]])
        seed = np.array([.001,.002,.003])
        estimate,rank,heading = face.match(seed,np.zeros(3),np.full(len(ANGLES),.6))
        self.assertEqual(rank,0)
        self.assertFalse(heading)
        np.testing.assert_array_equal(estimate,seed)


if __name__=='__main__':
    unittest.main()
