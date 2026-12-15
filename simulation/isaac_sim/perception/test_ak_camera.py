import unittest

import cv2
import numpy as np

from .ak_camera import CENTER, FOCAL, distort, pixels, slopes
from .basket_center import locate_basket
from .floor_balls import locate
from .test_basket_center import render


class CalibrationTest(unittest.TestCase):
    def test_radial_roundtrip(self):
        uv = np.array([[0,0], [2687,1519], [1343.5,759.5], [2500,320], [90,900]])
        for divisor in [1,2,4,8]:
            scaled = (uv+.5)/divisor-.5
            np.testing.assert_allclose(pixels(slopes(scaled, divisor), divisor), scaled, atol=.001)

    def test_ruler(self):
        # Previously observed 100-900 mm markings, at the second ruler position.
        u = 2687-np.array([289,588,883,1168,1728,2017,2311,2600])
        mm = np.array([100,200,300,400,600,700,800,900])
        measured = slopes(np.column_stack([u, np.full(len(u),605)]))[:,0]*524.4
        residual = measured+mm
        self.assertLess(np.std(residual), 2.0)

    def test_rendered_sphere(self):
        # Draw the tangent cone in ideal pinhole coordinates, warp to the
        # sensor, then pass that RGB geometry through the real detector.
        image = np.zeros((1520,2688,3),np.uint8)
        for dx, dy in [(0,0), (285,120), (-260,-95)]:
            image.fill(0)
            center = np.array([dx,dy,524.4-32.5])
            unit = center/np.linalg.norm(center)
            a = np.cross(unit,[0,1,0])
            a /= np.linalg.norm(a)
            b = np.cross(unit,a)
            theta = np.linspace(0,2*np.pi,360)[:,None]
            slope = np.tan(np.arcsin(32.5/np.linalg.norm(center)))
            rays = unit+slope*(a*np.cos(theta)+b*np.sin(theta))
            uv = CENTER+FOCAL*rays[:,:2]/rays[:,2:]
            cv2.fillConvexPoly(image,np.rint(uv).astype(np.int32),(35,35,210))
            sensor = distort(image)
            for reduced in (False,True):
                frame = cv2.resize(sensor,(1344,760),interpolation=cv2.INTER_AREA) if reduced else sensor
                row, = locate(frame,reduced=reduced)
                np.testing.assert_allclose([row['image_left_mm'],row['image_up_mm']],[-dx,-dy],atol=.5)

    def test_reduced_rim(self):
        frame = cv2.resize(render(218,-77),(1344,760),interpolation=cv2.INTER_AREA)
        row = locate_basket(frame,fast=True,reduced=True)
        np.testing.assert_allclose([row['image_left_mm'],row['image_up_mm']],[-218,77],atol=2)
