"""Round contact is a per-lane rig option, independent of the friction model."""

import unittest

from .lab import lane


class RoundTreads(unittest.TestCase):
    def test_legacy_and_opt_in(self):
        legacy = lane({}, 0)
        self.assertNotIn("round_treads", legacy)
        selected = lane({"round_treads": True, "parameters": {}}, 1)
        self.assertTrue(selected["round_treads"])
        self.assertEqual(legacy["params"], selected["params"])
        with self.assertRaises(ValueError):
            lane({"round_treads": "false"}, 2)

    def test_shape_and_radius(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch

        lane({}, 0)
        import twin_lab

        stage = MagicMock()
        tread = stage.GetPrimAtPath.return_value
        tread.GetTypeName.return_value = "Cylinder"
        physics = MagicMock()
        joint = physics.Joint.Get.return_value
        joint.GetBody1Rel.return_value.GetTargets.return_value = [MagicMock()]
        with patch.dict("sys.modules", {"pxr": SimpleNamespace(UsdPhysics=physics)}):
            twin_lab.round_contacts(
                stage,
                [lane({}, 0), lane({"round_treads": True, "radius_m": 0.0325}, 1)],
            )
        self.assertEqual(tread.SetTypeName.call_count, 3)
        tread.SetTypeName.assert_called_with("Sphere")
        tread.GetAttribute.assert_called_with("extent")
        tread.GetAttribute.return_value.Set.assert_called_with(
            [(-0.0325,) * 3, (0.0325,) * 3]
        )
        for call in physics.Joint.Get.call_args_list:
            self.assertIn("env_00001", call.args[1])

    def test_offset_normal_and_friction(self):
        import numpy as np

        from .tread_forces import resolve

        # Two 51 N patches each 1 mm behind the axle give +3 N at r=34 mm.
        center = np.zeros((1, 1, 3, 3))
        patches = {
            "arr_0": center,
            "arr_1": center + [1, 0, 0],
            "paths": [["/env_00000/Robot"]] * 3,
        }
        count = np.array([[[2]]])
        zero = count * 0
        for wheel in range(3):
            buffers = [
                np.full((1, 2, 1), 51.0),
                np.array([[[0, 0.001, -0.034]] * 2]),
                np.array([[[0, 0, 1]] * 2]),
                None,
                count if wheel == 0 else zero,
                zero,
                np.array([[[0, -1, 0]] * 2]),
                None,
                count if wheel == 0 else zero,
                zero,
            ]
            patches.update(
                {f"arr_{2 + 10 * wheel + i}": x for i, x in enumerate(buffers)}
            )
        n, f, eq = resolve(patches, [0])
        np.testing.assert_allclose(n.sum((0, 1, 2)), [0, 0, 102])
        np.testing.assert_allclose(f.sum((0, 1, 2)), [0, -2, 0])
        self.assertAlmostEqual(eq.sum(), 3.0)
