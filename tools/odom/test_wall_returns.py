from pathlib import Path
import unittest
from types import SimpleNamespace

try:
    import numpy as np
except ImportError as exc:
    raise unittest.SkipTest('Wall-return scoring requires NumPy') from exc

from measure_wall_returns import measure
from fit_face_range_profile import fit_profile


class WallReturnsTest(unittest.TestCase):
    def test_fit_residual_profile_weights_returns_after_base_calibration(self):
        angles=np.deg2rad(np.array([20.,22.,24.]))
        expected=1./np.cos(angles)
        def scans(path):
            observed=expected+.010+(.006 if path.name=='A' else -.003)
            if path.name=='B':
                observed[1:]=np.inf
            scan=SimpleNamespace(header=SimpleNamespace(frame_id='laser'),ranges=observed,
                                 range_min=.1,range_max=4.,angle_min=angles[0],angle_increment=angles[1]-angles[0])
            return [(0,scan)]
        setup=dict(distance_m=1.,normal_deg=0.,sector_deg=[19,25],face='west/rib')
        manifest=dict(base_calibration=dict(range_correction_m=.010),incidence_band_deg=[15,30],
                      captures=[dict(setup,path=path) for path in ('A','B')])
        profile=fit_profile(manifest,Path('.'),scans)
        self.assertEqual(profile['returns_by_face'],{'west/rib':4})
        self.assertAlmostEqual(profile['radial_bias_m_by_face']['west/rib'],.00375)
        with self.assertRaisesRegex(ValueError,'explicit base'):
            fit_profile(dict(manifest,base_calibration={}),Path('.'),scans)
        with self.assertRaisesRegex(ValueError,'valid in-band'):
            fit_profile(dict(manifest,incidence_band_deg=[30,45]),Path('.'),scans)

    def test_incidence_bins_use_wall_normal_on_reversed_scan(self):
        # Absolute incidence from the surveyed normal is 60, 30 and 0 degrees.
        angles = np.deg2rad([70., 40., 10.])
        expected = 1. / np.cos(angles - np.deg2rad(10.))
        geometry = dict(header=SimpleNamespace(frame_id='laser'), angle_min=angles[0],
                        angle_increment=angles[1]-angles[0], range_min=.1, range_max=4.)
        scans = [(1, SimpleNamespace(**geometry, ranges=expected+[.02,.003,.003])),
                 (2, SimpleNamespace(**geometry, ranges=[np.inf,expected[1]+.003,expected[2]+.003]))]
        output = measure(scans, 1., 10., (9.,71.), (45.,75.))
        near, far, empty = output['incidence_bins']
        self.assertEqual((near['returns'], far['returns'], empty['beams']), (4, 1, 0))
        self.assertAlmostEqual(near['radial_bias_mm'], 3.)
        self.assertAlmostEqual(far['radial_bias_mm'], 20.)
        self.assertEqual(far['missing_fraction'], .5)
        self.assertIsNone(empty['missing_fraction'])
        self.assertEqual(sum(b['beams'] for b in output['incidence_bins']), output['beams'])

    def test_incidence_boundaries_must_be_increasing(self):
        with self.assertRaisesRegex(ValueError, 'Incidence boundaries'):
            measure([], 1., 0., (-1.,1.), (60.,45.))

    def test_range_angle_cells_include_missing_returns_at_surveyed_distance(self):
        geom = dict(header=SimpleNamespace(frame_id='laser'), angle_min=0.,
                    angle_increment=np.pi/6, range_min=.1, range_max=5.)
        scans = [(1, SimpleNamespace(**geom, ranges=[1., np.inf, 2.04]))]
        output = measure(scans, 1., 0., (-1., 61.), (45.,), (1., 1.5))
        cells = output['range_incidence_bins']
        self.assertEqual(sum(c['beams'] for c in cells), 3)
        self.assertEqual([(c['beams'], c['returns']) for c in cells],
                         [(0,0), (2,1), (0,0), (0,0), (0,0), (1,1)])
        self.assertAlmostEqual(cells[-1]['radial_bias_mm'], 40.)
        self.assertIsNone(cells[-1]['max_range_m'])
        self.assertIsNone(cells[0]['missing_fraction'])
        self.assertEqual(output['incidence_bins'], measure(scans, 1., 0., (-1.,61.), (45.,))['incidence_bins'])
        for bad in ((0.,), (.5,.5), (np.nan,)):
            with self.assertRaisesRegex(ValueError, 'Range boundaries'):
                measure(scans, 1., 0., (-1.,61.), (), bad)

    def test_same_missing_fraction_distinguishes_beam_and_scan_loss(self):
        geom = dict(header=SimpleNamespace(frame_id='laser'), angle_min=0.,
                    angle_increment=.01, range_min=.1, range_max=5.)
        def cell(pattern):
            scans = [(i, SimpleNamespace(**geom, ranges=v)) for i,v in enumerate(pattern)]
            empty, observed = measure(scans, 1., 0., (-1.,1.), (), (.5,))['range_incidence_bins']
            self.assertIsNone(empty['longest_empty_run_scans'])
            return observed
        diffuse = cell([[1.,np.inf]]*4)
        burst = cell([[1.,1.], [np.inf,np.inf], [np.inf,np.inf], [1.,1.]])
        self.assertEqual(diffuse['missing_fraction'], burst['missing_fraction'])
        self.assertEqual((diffuse['longest_empty_run_scans'], burst['longest_empty_run_scans']), (0,2))
        self.assertEqual(burst['scans_without_returns'], 2)
