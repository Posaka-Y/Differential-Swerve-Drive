import copy
import unittest

from tools.dsd import test_readiness
from tools.dsd.report import evaluate
from tools.dsd.telemetry import Telemetry
from tools.link import dsd_link as link


class StageTests(unittest.TestCase):
    def setUp(self):
        fixture = test_readiness.Logic()
        fixture.setUp()
        self.snap, self.fields = fixture.snap, fixture.fields
        self.snap.pop("upper")
        self.fields.update(odom_tx_drops=106, odom_boot=132, odom_link_age_ms=2,
                           odom_tx_fault_reason=7, can1_rx_loss_events=0)
        self.before = copy.deepcopy(self.snap)

    def checks(self, stage):
        report = evaluate(self.snap, "monitor", stage=stage, no_upper=stage != "unpowered",
                          previous=self.before, window_ms=1100)
        return {v["check"]: v for v in report["checks"]}

    def test_steady_and_active(self):
        for stage in ("unpowered", "bench", "ground"):
            self.fields.update(odom_tx_drops=106, odom_link_age_ms=2)
            checks = self.checks(stage)
            self.assertFalse([v for v in checks.values() if v["result"] == "FAIL"])
            odom = checks["ODOM link"]
            self.assertEqual(odom["result"], "WARN")
            self.assertEqual(odom["boot_history"]["odom_tx_drops"], 106)
            self.assertEqual(odom["window_delta"]["odom_tx_drops"], 0)
            self.fields["odom_tx_drops"] += 1
            self.assertEqual(self.checks(stage)["ODOM link"]["result"], "FAIL")
            self.fields.update(odom_tx_drops=106, odom_link_age_ms=1000)
            stale = self.checks(stage)["ODOM link"]
            self.assertEqual(stale["result"], "FAIL")
            self.assertIsNone(stale["window_delta"]["odom_tx_drops"])

    def test_reset_saturation_and_fault(self):
        for boot, count in [(133, 106), (132, 65535), (132, 0)]:
            self.fields.update(odom_boot=boot, odom_tx_drops=count)
            self.assertIsNone(self.checks("bench")["ODOM link"]["window_delta"]["odom_tx_drops"])
        self.snap["wheels"][1]["fault_code"] = 17
        self.assertIn("17", self.checks("bench")["drive"]["detail"])

    def test_usb_and_can(self):
        self.before["power"].update(usb_drops=5, can_drops=6)
        self.snap["power"].update(usb_drops=5, can_drops=6)
        self.assertEqual(self.checks("bench")["CAN drops"]["result"], "WARN")
        self.snap["power"]["usb_drops"] += 1
        self.assertEqual(self.checks("bench")["CAN drops"]["result"], "FAIL")


class WireTests(unittest.TestCase):
    def test_extensions(self):
        self.assertEqual(link.DEV_HOST.to_bytes(4, "little"), b"DEV1")
        for kind, code, fmt in [(link.POLARITY_SET, 0x16, "<QQQB"),
                                (link.POLARITY_ACK, 0x8D, "<QQQB"),
                                (link.ODOM_RECOVERY, 0x8C, "<QI")]:
            self.assertEqual((kind, link.LAYOUT[kind].format), (code, fmt))

    def test_filtered_and_reset(self):
        t, sync = Telemetry("serial"), link.TimeSyncEstimator()
        for i in range(5):
            tx = (i + 1)*10**9
            mid = tx//1000 + 100
            t.synchronize(sync, tx, mid, mid, tx + (10000000 if i == 4 else 200000))
        fields = t.fields(0, sync)
        self.assertGreater(fields["sync_raw_us"], 1000)
        self.assertEqual(fields["sync_us"], 0)
        self.assertNotIn("sync_us", t.fields(0, link.TimeSyncEstimator()))
