import unittest

import numpy as np

from tools.odom.build_corridor_map import build_map, check_coverage


class BuildCorridorMapTest(unittest.TestCase):
    def setUp(self):
        self.edges = np.array([[0, 0, 0, 4], [2, 4, 2, 0], [0, 2, 1, 2]], dtype=float)
        self.names = ['left', 'right', 'rib']
        self.faces = ['left', 'right']

    def report(self, y, left, right):
        return dict(normal_deg=0., laser_map_xy_m=[1., y], low_offset_m=left,
                    high_offset_m=right, range_correction_m=.001)

    def test_independent_faces_reversed_station_order_and_attached_rib(self):
        stations = [self.report(3, .03, 1.99), self.report(1, .01, 2.01)]
        check = [self.report(2, .019, 2.002)]
        m, residuals = build_map(self.edges,self.names,self.faces,stations,check)
        self.assertEqual(m['face_names'].tolist(), ['left']*3 + ['right']*3 + ['rib'])
        np.testing.assert_allclose(m['edges'][0], [.01,0,.01,1])
        np.testing.assert_allclose(m['edges'][3], [1.99,4,1.99,3])
        np.testing.assert_allclose(m['edges'][-1], [.02,2,1,2])
        self.assertAlmostEqual(residuals[0]['low_error_mm'], 1.)
        self.assertAlmostEqual(residuals[0]['high_error_mm'], -2.)
        self.assertAlmostEqual(residuals[0]['width_error_mm'], -3.)
        self.assertAlmostEqual(residuals[0]['center_error_mm'], -.5)
        self.assertEqual(m['range_correction_m'], .001)

    def test_check_at_fit_station_does_not_cover_interval_interior(self):
        checks = [dict(along_m=x,low_error_mm=lo,high_error_mm=hi)
                  for x,lo,hi in [(4., -3., 2.), (1., -1., 8.), (5., 12., 0.)]]
        a,b = check_coverage([0.,5.,9.], checks)
        self.assertEqual(a['check_count'], 2)
        self.assertEqual((a['gap_start_m'],a['gap_end_m']), (1.,4.))
        self.assertEqual(a['worst_check'],dict(along_m=1.,side='high',error_mm=8.))
        self.assertIsNone(b['worst_check'])
        self.assertEqual(b['longest_gap_m'],4.)

    def test_reject_invalid_or_incompatible_stations(self):
        station = self.report(1, 0., 2.)
        for other in (station, dict(station,normal_deg=180.),
                      dict(station,range_correction_m=.002), self.report(5, 0., 2.)):
            with self.assertRaises(ValueError):
                build_map(self.edges,self.names,self.faces,[station, other])
        with self.assertRaisesRegex(ValueError, 'coverage'):
            build_map(self.edges,self.names,self.faces,[station,self.report(3,0.,2.)],
                      [self.report(3.5,0.,2.)])
