import unittest
import numpy as np
import cv2

from .held_ball import HoldTracker, observe


class GripTest(unittest.TestCase):
    def test_visible_lip(self):
        for name, bgr in [('red',(35,30,200)), ('blue',(200,45,30)), ('empty',None)]:
            image = np.full((760,1344,3),185,np.uint8)
            # Background ball visible only to the side of the nozzle.
            cv2.circle(image,(509,55),53,(200,20,10),-1)
            if bgr:
                cv2.circle(image,(678,-35),205,bgr,-1)
            cv2.circle(image,(678,-68),205,(20,20,20),-1)
            self.assertEqual(observe(image),name)
        self.assertEqual(observe(np.zeros_like(image)), 'unknown')

    def test_fresh_evidence(self):
        tracker = HoldTracker()
        self.assertEqual([tracker.update('red', t) for t in (0,.03,.06)],
                         ['unknown','unknown','red'])
        self.assertEqual(tracker.update('empty',.1),'unknown')
        self.assertEqual(tracker.update('empty',.13),'unknown')
        self.assertEqual(tracker.update('empty',.16),'empty')
        self.assertEqual(tracker.update('empty',.6),'unknown')
