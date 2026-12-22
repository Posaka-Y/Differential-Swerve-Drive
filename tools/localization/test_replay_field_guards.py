import unittest

from tools.localization.replay_field_guards import guards


class FieldGuards(unittest.TestCase):
    def setUp(self):
        self.events = [{"event": "float_step", "kind": "trajectory", "t": 1.},
                       {"event": "float_profile_done", "t": 2.},
                       {"event": "manual_end", "t": 3., "reason": "Node permission lost"}]
        self.states = [(1.1, f"u{i}_state", {"flags": 61}) for i in range(1, 4)]

    def test_excludes_idle_and_ignores_reason(self):
        self.events.append({"event": "trajectory_fb", "t": 1.2, "yaw_err_deg": 5.})
        self.states.extend([(2., "u3_state", {"flags": 60}), (2.5, "u1_state", {"flags": 60})])
        self.assertEqual(guards(self.events, self.states), {})

    def test_independent_first_hits(self):
        self.events.extend({"event": "trajectory_fb", "t": t, "yaw_err_deg": -5.1}
                           for t in (.9, 1.25, 1.5))
        self.states.append((1.75, "u3_state", {"flags": 60}))
        self.assertEqual(guards(self.events, self.states), {"heading": .25, "u3_permission": .75})

    def test_missing_activation(self):
        with self.assertRaises(ValueError):
            guards(self.events, self.states[:2])
