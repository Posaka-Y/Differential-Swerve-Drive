import json
import unittest

import numpy as np
from analyze import OUT, at, movement, remove


class TestHold(unittest.TestCase):
    def test_signed_mix(self):
        terms, without = remove([0, -957, -235, -128, -268, 0, 0, -361, 0])
        self.assertEqual(terms["sFF"], -200)
        self.assertEqual(without["dI"], [-596, -596])
        self.assertEqual(without["sI"], [-689, 33])
        self.assertEqual(without["band"], [-629, 93])

    def test_rest_and_tail(self):
        z = np.zeros((900, 2))
        z[670:, 1] = np.minimum(np.arange(230), 60)
        self.assertEqual(movement(z, 700, 740), (1, 676, 740))
        self.assertEqual(movement(z[:800], 700, 740), (1, 676, None))

    def test_no_future(self):
        x = np.array([[10, 1], [30, 2]])
        self.assertEqual(at(x, 29)[1], 1)
        with self.assertRaises(ValueError):
            at(x, 9)

    def test_report(self):
        data = json.loads((OUT / "results.json").read_text())
        for prefix, total, counts in [
            ("multi", 27, [10, 1, 1]),
            ("cross", 60, [1, 1, 1]),
        ]:
            holds = [
                (k, h)
                for f, r in data.items()
                if f.startswith(prefix)
                for k, h in r.items()
                if k.startswith("ID")
            ]
            self.assertEqual(len(holds), total)
            self.assertEqual(
                [
                    sum(len(h["events"]) for k, h in holds if k.startswith("ID" + i))
                    for i in "123"
                ],
                counts,
            )
        self.assertEqual((OUT / "waves.html").read_text().count("<svg"), 15)
