import unittest

from tools.fullrate.bus_errors import TRACE, bursts, drive, pose_age


def row(us, unit=3, tec=(0, 0), rec=(0, 0), errors=0):
    return drive(us, unit, TRACE.pack(1, 2, 0, 0, *[0]*8, 0, 0, 0, 0, *tec, *rec, *[0]*11, 64, errors))


class BusErrors(unittest.TestCase):
    def test_layout_and_grouping(self):
        self.assertEqual(TRACE.size, 64)
        rows = [row(0), row(1000, tec=(44, 149), rec=(115, 0)), row(21000, errors=2048),
                row(900000, tec=(1, 0)), row(900000, unit=1, rec=(0, 3))]
        found = bursts(rows)
        self.assertEqual([(b["unit"], b["n"]) for b in found], [(3, 2), (3, 1), (1, 1)])
        self.assertEqual((found[0]["tec"], found[0]["rec"], found[0]["errors"]), ([44, 149], [115, 0], 2048))
        self.assertEqual(found[0]["bus"], 0)  # the always-set format bit is not an error

    def test_pose_age(self):
        self.assertEqual(pose_age([5, 1500, 12000], [1000, 11000]), [.5, 1.])


if __name__ == "__main__":
    unittest.main()
