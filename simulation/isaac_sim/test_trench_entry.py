"""Integration check with the opening snapshot, field CAD and host arm core."""

import unittest
import numpy as np
from trench_entry import ROOT, Clearance, generate, snapshot


class TrenchEntryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frame = snapshot(
            ROOT / "tmp/four-ball-entry/integration-six-repeat/trace.jsonl"
        )
        cls.guard = Clearance(
            ROOT / "tmp/upper-path/host/libupper_arm_path.so", {}, None
        )

    def test_post_opening_routes(self):
        for start, front, blocked in (
            (self.frame["pose"], [3.5, 2.481, 0], False),
            ([1.47, 2.93, 94], [3.5, 2.481, 0], False),
            ([1.47, 2.93, 94], [3.53, 2.501, 0], False),
            (self.frame["pose"], [3.5, 2.481, 0], True),
        ):
            with self.subTest(start=start, front=front, blocked=blocked):
                result = generate(
                    self.guard,
                    self.frame,
                    start,
                    [-90.0] * 3,
                    3,
                    np.array(front),
                    60.0,
                    blocked,
                )
                if blocked:
                    self.assertEqual(result["status"], "no_route")
                    self.assertNotIn("trajectory", result)
                    continue
                self.assertEqual(result["status"], "ready")
                p = result["trajectory"]
                np.testing.assert_allclose(p["pose_xy_rad"][0][:2], start[:2])
                np.testing.assert_allclose(
                    p["pose_xy_rad"][-1][:2], result["waypoints"][-1][:2]
                )
                # At the first west-mouth crossing the velocity must point aft.
                pose = np.array(p["pose_xy_rad"])
                i = np.flatnonzero((pose[:-1, 0] < 1.962) & (pose[1:, 0] >= 1.962))[0]
                velocity = np.diff(pose[i : i + 2, :2], axis=0)[0]
                rear = np.array([-np.sin(pose[i, 2]), np.cos(pose[i, 2])])
                self.assertGreater(velocity @ rear / np.linalg.norm(velocity), 0.99)
                self.assertGreater(rear[0], 0.999)
                np.testing.assert_allclose(p["wheel_rpm"][-1], 0.0, atol=1e-8)
                np.testing.assert_allclose(
                    result["handoff"]["rim_xyz_m"], np.array(front) + [-0.1475, 0, 0.35]
                )
                self.assertLessEqual(p["bound_rpm"], 60.000001)


if __name__ == "__main__":
    unittest.main()
