import unittest
from unittest.mock import Mock, patch

from upper_rz_inputs import CONTACTS, counters, diff, levels, observe


class Rz(unittest.TestCase):
    def test_machine_terms(self):
        self.assertEqual(list(CONTACTS.values()), [2, 3, 5, 4])
        for mask in range(64):
            self.assertEqual(
                levels(mask),
                {
                    "z_lower": bool(mask & 4),
                    "z_upper": bool(mask & 8),
                    "r_retract": bool(mask & 32),
                    "r_extend": bool(mask & 16),
                },
            )

    def test_earlier_edges_not_recounted(self):
        tool = Mock()
        tool.query.side_effect = lambda op, n: (0, 0, 6, 6, n)
        a = counters(tool)
        b = counters(tool)
        b["r_retract"].update(rise=7, fall=7)
        self.assertEqual([k for k, v in diff(a, b).items() if v["both_edges"]], ["r_retract"])
        self.assertRaises(RuntimeError, diff, b, a)

    @patch("upper_rz_inputs.event")
    def test_read_only(self, log):
        time = [1]

        def reply(op, idx=None):
            if op == b"LIMT":
                return 0, 0, 0, 0, idx
            self.assertEqual(op, b"STAT")
            time[0] += 1
            return time[0], 0, 0, 0, 48 << 16

        tool = Mock()
        tool.query.side_effect = reply
        observe(tool, 0)
        self.assertEqual(log.call_args_list[1].kwargs["opposite_pair_high"], ["r"])
