import unittest

from tools.current_size import sizes


class CurrentSizeTests(unittest.TestCase):
    def test_constant_channels(self):
        self.assertEqual(sizes([1, -2, 3, -4]*5), (10, 12))

    def test_extreme_transition_uses_raw(self):
        self.assertEqual(sizes([v for v in [-32768, 32767]*2+[-32768] for _ in range(4)]), (40, 40))

    def test_single_bit_channel(self):
        self.assertEqual(sizes([v for i in range(5) for v in (-i, 0, 0, 0)]), (11, 13))
