import base64

import numpy as np
import pytest

from analyze_course_residual import bins, robust, rotation


def test_same_wall_strip_recovers_translation_with_angled_start():
    beams = np.array([rotation(a)[:, 0] for a in np.linspace(-124, -55, 300)])
    yaw = 2.
    course_beams = beams @ rotation(yaw).T

    def sample(body_x, actual_y, predicted_y):
        ranges = (-1.5-actual_y)/course_beams[:, 1]
        encoded = base64.b64encode(np.round(1000*ranges).astype('<i2')).decode()
        scan = dict(ranges_mm=encoded, walls=dict(wall0=dict(normal_deg=-90-yaw, d_m=1.5+actual_y)))
        return bins(scan, beams, (body_x, predicted_y), yaw, np.zeros(2))

    start = sample(0, 0, 0)
    prediction = .4*np.sin(np.radians(yaw))
    moving = sample(.4, .023, prediction)
    residual = np.median([start[i]-moving[i] for i in start.keys() & moving.keys()])
    assert prediction + residual == pytest.approx(.023, abs=.001)
    assert robust([2, 2, 2, 40], .03) == 2
