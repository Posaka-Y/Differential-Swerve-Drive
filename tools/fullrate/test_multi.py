import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from tools.dsd import test_readiness
from tools.fullrate import multi_check as check
from tools.fullrate.multi_plan import Hold, Pad
from tools.fullrate.multi_review import spikes, stats, unwrap
from tools.fullrate.repeat_host import digest, overlay
from tools.fullrate.rpm_trials import build


class MultiTests(unittest.TestCase):
    def test_limits(self):
        for reason, steps in [
            ("過速度", [(0.02, 30), (0.04, 30)]),
            ("継続", [(0.02, 4), (0.53, 5)]),
            ("位置", [(0.02, 4, 0.003), (0.04, 0, 0.004), (0.06, 0, 0.0051)]),
            ("方位", [(0.02, 0, 0, 0.009)]),
            ("並進", [(0.02, 0, 0, 0, 0.03)]),
            ("期限", [(7.91, 0)]),
        ]:
            with self.subTest(reason=reason):
                h = Hold(0)

                def step(t, w, x=0, yaw=0, v=0, h=h):
                    h.observe(
                        t + 1.6,  # 整定期間の後
                        (0, x, 0, yaw, v, 0, 0),
                        (0, w, 0),
                        abs(w) < 3 and v < 0.01,
                        3,
                        "home",
                    )

                step(-0.6, 0)  # 整定中に最初の静止
                with self.assertRaisesRegex(RuntimeError, reason):
                    for args in steps:
                        step(*args)
        h = Hold(0)
        h.observe(0, (0,) * 7, (80, 0, 0), False, 3, "turn")
        with self.assertRaisesRegex(RuntimeError, "静止せず"):
            h.observe(1.51, (0,) * 7, (4, 0, 0), False, 3, "turn")

    def test_settling(self):
        # 065940: 整定中の4回の揺れは従来どおり継続。ずれの基準は最初の静止。
        h = Hold(0)
        for j in range(9):
            h.observe(j * 0.02, (0,) * 7, (10 * (j % 2), 0, 0), not j % 2, 3, "home")
        self.assertFalse(h.events)
        with self.assertRaisesRegex(RuntimeError, "位置"):
            h.observe(1.6, (0, 0.006, 0, 0, 0, 0, 0), (0, 0, 0), True, 3, "home")

    def test_count_is_recorded_only(self):
        h = Hold(0)
        for j in range(21):
            h.observe(1.4 + j * 0.2, (0,) * 7, (15 * (j % 2), 0, 0), not j % 2, 5, "turn")
        self.assertEqual(len(h.events), 10)
        self.assertTrue(all(e["recovery_s"] for e in h.events))

    def test_single(self):
        h = Hold(0)
        for j, w in enumerate((0, 255, 0, 8, 0)):
            h.observe(0.02 * j, (0,) * 7, (w, 0, 0), not w, 3, "start")
        self.assertEqual(len(h.events), 2)
        self.assertAlmostEqual(h.events[1]["recovery_s"], 0.02)
        b = np.zeros((5, 15), dtype=int)
        b[:, 5:7] = 1
        b[2, 11] = 255
        self.assertEqual(len(list(spikes(b))), 1)
        b[3, 13] = 20
        self.assertFalse(list(spikes(b)))

    def test_pad(self):
        info = SimpleNamespace(value=128, min=0, max=255)
        ev = SimpleNamespace(type=1, code=2, value=1, timestamp=lambda: 10)
        e = SimpleNamespace(EV_KEY=1, BTN_START=2, EV_ABS=3, ABS_Y=4)
        with patch.dict("sys.modules", evdev=SimpleNamespace(ecodes=e)):
            p = Pad(SimpleNamespace(absinfo=lambda _: info, read=lambda: [ev]))
            self.assertFalse(p.check(True, 10))
            list(p.read())
            self.assertFalse(p.check(True, 10.05))
            self.assertTrue(p.check(True, 10.01))
            p.started = True
            with self.assertRaisesRegex(RuntimeError, "Options"):
                list(p.read())
            info.value = 0
            with self.assertRaisesRegex(RuntimeError, "stick"):
                p.check(False, 10)

    def test_wrap(self):
        a = np.zeros((140000, 3), dtype=np.int64)
        a[:, 1] = np.arange(1, len(a) + 1) % 65536
        unwrap(a, len(a))
        np.testing.assert_array_equal(a[:, 1], np.arange(1, len(a) + 1))
        a[80000, 1] -= 10
        with self.assertRaises(ValueError):
            unwrap(a, len(a))

    def test_preflight(self):
        t = test_readiness.Logic()
        t.setUp()
        t.fields.update(
            build_id=check.TAGS[0],
            peer_mask=15,
            peer_age_ms=5,
            drive_link_age_ms=5,
            odom_link_age_ms=5,
        )
        for i, name in enumerate(("drive1", "drive2", "drive3", "odom"), 1):
            t.fields[name + "_tag"] = check.TAGS[i]
            t.fields[name + "_boot"] = i
            t.fields[name + "_mismatch"] = 0
        for k in check.COUNTERS:
            t.fields[k] = 0
        first = check.sample(t.snap)
        self.assertTrue(check.compare([first, first])["ok"])
        for name, value in [
            ("motor_en", 1),
            ("drive2_tag", "00000000"),
            ("odom_tx_drops", 1),
            ("drive2_boot", 6),
        ]:
            with patch.dict(t.fields, {name: value}):
                result = check.compare([first, check.sample(t.snap)])
                self.assertFalse(result["ok"])
                if name == "odom_tx_drops":
                    self.assertEqual(result["counters"][name]["delta"], 1)
                if name == "drive2_boot":
                    self.assertIsNone(result["counters"]["odom_tx_drops"]["delta"])
        with patch.dict(t.fields, odom_tx_drops=65535):
            self.assertIsNone(
                check.compare([first, check.sample(t.snap)])["counters"][
                    "odom_tx_drops"
                ]["delta"]
            )

    def test_stats(self):
        h = {"hold": 1, "duration_ms": 1000, "censored": True, "events": [1]}
        items = [(key, deepcopy(h)) for key in ("a", "a", "b")]
        s = stats(items)
        self.assertEqual(
            (s["affected"], s["events"], s["seconds"], s["censored"]), (2, 3, 2.0, 2)
        )

    @unittest.skipUnless(os.getenv("DSD_TRIAL_SOURCE"), "pinned source")
    def test_legacy_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "trial"
            build(Path(os.environ["DSD_TRIAL_SOURCE"]), path)
            for v, tag, sha in [
                (
                    "A",
                    0x88922300,
                    "3ca04c69ed5a1fb7662c46feb90a9dcddaf045997a515d72c69c7ce69c49d9de",
                ),
                (
                    "C",
                    0xBBD6FE80,
                    "61ce60d1aa319742f3ca60d81543d31701786bf3f5a410984d5769de1ec13dd3",
                ),
            ]:
                import shutil

                shutil.copytree(path / "rpm30", path / v)
                pkg = overlay(path / v, v, tag)
                self.assertEqual(digest(pkg / "roundtrip_node.py"), sha)
                self.assertEqual(
                    digest(pkg / "repeat_plan.py"),
                    "0ff7b9dacf95c631dd12053a2808d502aa10362dba0e0250beab8a0c29e758e4",
                )
                self.assertEqual(
                    digest(pkg / "trial_recorder_node.py"),
                    "1b25834d330bd853a29b982af4a41676212cc4a857267b43a7c9c88e73bd6efe",
                )
