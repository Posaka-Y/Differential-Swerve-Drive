import unittest

import numpy as np

from high_speed_timing import ANGLES, MOUNT, wall_scan
from survey_timber import survey_bay, survey_members


class SurveyTest(unittest.TestCase):
    def test_two_shifted_faces(self):
        # Interior corner of a bay, with mounting error in both directions.
        edges = np.array([[2.,1.,2.,3.],[.5,3.,2.,3.]])
        delta = np.array([.008,-.005])
        physical = edges + np.tile(delta,2)
        seed = np.array([.8,1.8,0.4])
        ranges,valid = wall_scan(np.tile(seed,(len(ANGLES),1)),np.zeros(len(ANGLES)),
                                 7.,7.,2.,physical)
        scans = [np.where(valid,ranges,np.inf)]*5
        offset,count = survey_bay(
            edges,['B_East/west','B_North/south'],'B',scans,seed,np.array([MOUNT,0.,0.]))
        np.testing.assert_allclose(offset,[*delta,0.],atol=1e-5)
        self.assertEqual(count,5)
        members = survey_members(edges,['B_East/west','B_North/south'],'B',scans,seed,np.array([MOUNT,0.,0.]))
        np.testing.assert_allclose(members['B_East'],[delta[0],0.,0.],atol=1e-5)
        np.testing.assert_allclose(members['B_North'],[0.,delta[1],0.],atol=1e-5)
        with self.assertRaisesRegex(ValueError,'two independent faces'):
            survey_bay(edges,['B_East/west','other_North/south'],'B',scans,seed,np.array([MOUNT,0.,0.]))


if __name__=='__main__':
    unittest.main()
