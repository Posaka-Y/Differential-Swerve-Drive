import unittest

try:
    import numpy as np
except ImportError as exc:
    raise unittest.SkipTest('Range calibration requires NumPy') from exc

from range_calibration import RangeCalibration


class RangeCalibrationTest(unittest.TestCase):
    def test_split_uses_raw_reading_and_preserves_missing(self):
        calibration = RangeCalibration(.005, 2., .010)
        readings = np.array([1.9, 2., 2.001, np.inf])
        np.testing.assert_allclose(calibration.apply(readings), [1.895, 1.995, 1.991, np.inf])
        self.assertEqual(calibration, RangeCalibration.from_metadata(calibration.metadata()))

    def test_legacy_and_incomplete_metadata(self):
        for meta in ({}, {'range_correction_m': .01}):
            model = RangeCalibration.from_metadata(meta)
            self.assertIsNone(model.far)
            self.assertAlmostEqual(model.apply(np.array([3.]))[0], 3. - meta.get('range_correction_m', 0.))
        with self.assertRaises(ValueError):
            RangeCalibration.from_metadata({'range_split_m': 2.})
