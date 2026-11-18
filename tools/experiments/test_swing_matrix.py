import copy
import json
import unittest
from run_swing_matrix import expanded_conditions,MANIFEST


class Matrix(unittest.TestCase):
    def setUp(self):self.manifest=json.loads(MANIFEST.read_text())
    def test_full_plan_has_reachable_reference_and_capture_margin(self):
        ids=[r['id'] for r in self.manifest['conditions']]
        for r in expanded_conditions(self.manifest,ids):
            if 'static_seconds' not in r:
                self.assertTrue(r['reference_leg']['requested_speed_reachable'])
                self.assertLessEqual(r['reference_duration_s']+3,r['capture_seconds'])
                self.assertLessEqual(r['capture_hz']*r['capture_seconds'],1700)
    def test_cannot_skip_amplitude_qualification(self):
        with self.assertRaises(ValueError):expanded_conditions(self.manifest,['B'])
        with self.assertRaises(ValueError):expanded_conditions(self.manifest,['S0','Q3'])
    def test_short_capture_and_impossible_speed_rejected(self):
        for field,value in [('capture_seconds',5),('vmax',2)]:
            m=copy.deepcopy(self.manifest)
            m['conditions'][1][field]=value
            with self.assertRaises(ValueError):expanded_conditions(m,['S0','Q1'])

if __name__=='__main__':unittest.main()
