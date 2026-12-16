import unittest

from upper_z_position import decode_position, contact_info, MM_PER_COUNT, ManualZ


class PositionTest(unittest.TestCase):
    def test_manual_stable_reference_and_gap(self):
        z = ManualZ()
        self.assertIsNone(z.update(100, 0, 8))
        self.assertIsNone(z.update(200, 1, 8))
        self.assertAlmostEqual(z.update(300, 0, 8), 201.508)
        self.assertAlmostEqual(z.update(400, 3348, 0), 200.508, places=3)
        self.assertIsNone(z.update(800, 3348, 0))

    def test_contact(self):
        self.assertEqual(contact_info(4, 4)["cad_contact_mm"], -157.242)
        self.assertEqual(contact_info(8, 8)["cad_contact_mm"], 201.508)
        for raw, stable in [(12, 12), (4, 0), (0, 0)]:
            self.assertIsNone(contact_info(raw, stable)["cad_contact_mm"])

    def test_axis_direction_and_stale_anchor(self):
        flags = (1 << 17) | (1 << 16) | (8 << 12) | (8 << 8)
        packed = (32000 << 16) | 32100
        row = decode_position((200, 199, packed, 100, flags))
        self.assertAlmostEqual(row["z_model_mm"], 201.508 - 100 * MM_PER_COUNT)
        for ms, status in [(211, flags), (200, flags | 0xcc), (200, flags & ~(8 << 12))]:
            row = decode_position((ms, 199, packed, 100, status))
            self.assertIsNone(row["z_model_mm"])
            self.assertEqual(row["edge_encoder_raw"], 32000)
